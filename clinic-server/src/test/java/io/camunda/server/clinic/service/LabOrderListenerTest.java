package io.camunda.server.clinic.service;

import com.fasterxml.jackson.databind.ObjectMapper;
import io.camunda.server.clinic.dto.LabOrderEvent;
import org.junit.jupiter.api.Test;
import static org.junit.jupiter.api.Assertions.assertThrows;
import static org.mockito.Mockito.*;

class LabOrderListenerTest {
    @Test
    void decodesStructuredEventAndInvokesIdempotentService() {
        LabOrderService service = mock(LabOrderService.class);
        var listener = new LabOrderListener(service, new ObjectMapper());
        listener.receive("{\"orderId\":\"test-order\",\"treatmentId\":42,\"treatmentType\":\"Teeth Whitening\"}",
                0, 3L);
        verify(service).processReceivedEvent(new LabOrderEvent("test-order", 42L, "Teeth Whitening"));
    }

    @Test
    void corruptPayloadIsNotSilentlyAcknowledged() {
        LabOrderService service = mock(LabOrderService.class);
        var listener = new LabOrderListener(service, new ObjectMapper());
        assertThrows(IllegalArgumentException.class, () -> listener.receive("{not-json", 0, 3L));
        verifyNoInteractions(service);
    }

    @Test
    void domainFailureIsPropagatedToKafkaErrorHandler() {
        LabOrderService service = mock(LabOrderService.class);
        var listener = new LabOrderListener(service, new ObjectMapper());
        doThrow(new IllegalArgumentException("Invalid order")).when(service)
                .processReceivedEvent(any(LabOrderEvent.class));
        assertThrows(IllegalArgumentException.class, () -> listener.receive(
                "{\"orderId\":\"unknown\",\"treatmentId\":42,\"treatmentType\":\"Teeth Whitening\"}", 0, 3L));
    }
}
