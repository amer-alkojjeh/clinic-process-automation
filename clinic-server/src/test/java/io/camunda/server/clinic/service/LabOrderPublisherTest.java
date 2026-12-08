package io.camunda.server.clinic.service;

import com.fasterxml.jackson.databind.ObjectMapper;
import io.camunda.server.clinic.dto.LabOrder;
import io.camunda.server.clinic.repository.LabOrderRepository;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.springframework.kafka.core.KafkaTemplate;

import java.util.List;
import java.util.concurrent.CompletableFuture;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertTrue;
import static org.mockito.ArgumentMatchers.anyString;
import static org.mockito.Mockito.*;

class LabOrderPublisherTest {
    private LabOrderRepository repository;
    private LabOrderService workflow;
    private KafkaTemplate<String, String> kafka;
    private LabOrderPublisher publisher;
    private LabOrder order;

    @SuppressWarnings("unchecked")
    @BeforeEach
    void setUp() {
        repository = mock(LabOrderRepository.class);
        workflow = mock(LabOrderService.class);
        kafka = mock(KafkaTemplate.class);
        publisher = new LabOrderPublisher(repository, workflow, kafka, new ObjectMapper());
        order = new LabOrder();
        order.setOrderId("550e8400-e29b-41d4-a716-446655440000");
        order.setTreatmentId(42L);
        order.setTreatmentType("Teeth Whitening");
        order.setStatus(LabOrder.Status.QUEUED);
        when(repository.findTop20ByStatusOrderByCreatedAtAsc(LabOrder.Status.QUEUED))
                .thenReturn(List.of(order));
    }

    @Test
    void publishesPersistedOrderDescriptionWithoutInventedProductId() {
        when(kafka.send(anyString(), anyString(), anyString()))
                .thenReturn(CompletableFuture.completedFuture(null));

        publisher.publishQueuedOrders();

        var payload = org.mockito.ArgumentCaptor.forClass(String.class);
        verify(kafka).send(eq("order-topic"), eq(order.getOrderId()), payload.capture());
        assertTrue(payload.getValue().contains("\"treatmentType\":\"Teeth Whitening\""));
        assertTrue(!payload.getValue().contains("\"productId\""));
        verify(workflow).acknowledgePublished(order.getOrderId());
    }

    @Test
    void interruptedPublisherPreservesInterruptAndDoesNotAcknowledge() {
        when(kafka.send(anyString(), anyString(), anyString()))
                .thenReturn(new CompletableFuture<>());

        try {
            Thread.currentThread().interrupt();
            publisher.publishQueuedOrders();
            assertTrue(Thread.currentThread().isInterrupted(),
                    "The scheduler must preserve an interruption for shutdown");
            verify(workflow, never()).acknowledgePublished(anyString());
        } finally {
            // Clear interrupt so it cannot affect another JUnit test.
            Thread.interrupted();
        }
    }

    @Test
    void acknowledgedKafkaSendWithDatabaseFailureRetriesSamePersistedOrder() {
        // The producer has successfully delivered the event, but storing the
        // acknowledgement fails. Replaying the same stable order ID is safe
        // because the consumer verifies the persisted order's terminal state.
        when(kafka.send(anyString(), anyString(), anyString()))
                .thenReturn(CompletableFuture.completedFuture(null));
        doThrow(new IllegalStateException("Database acknowledgement failed"))
                .doNothing()
                .when(workflow).acknowledgePublished(order.getOrderId());

        publisher.publishQueuedOrders();
        publisher.publishQueuedOrders();

        var payloads = org.mockito.ArgumentCaptor.forClass(String.class);
        verify(kafka, times(2)).send(eq("order-topic"), eq(order.getOrderId()), payloads.capture());
        verify(workflow, times(2)).acknowledgePublished(order.getOrderId());
        assertEquals(payloads.getAllValues().get(0), payloads.getAllValues().get(1),
                "A retry must retain the original Kafka order identity and payload");
    }

    @Test
    void failedKafkaAcknowledgementDoesNotMarkOrderAsPublished() {
        when(kafka.send(anyString(), anyString(), anyString()))
                .thenReturn(CompletableFuture.failedFuture(new IllegalStateException("Kafka unavailable")));

        publisher.publishQueuedOrders();

        verify(workflow, never()).acknowledgePublished(anyString());
        verify(repository).findTop20ByStatusOrderByCreatedAtAsc(LabOrder.Status.QUEUED);
    }
}
