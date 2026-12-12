package io.camunda.server.clinic.service;

import io.camunda.server.clinic.dto.LabOrder;
import io.camunda.server.clinic.dto.LabOrderEvent;
import io.camunda.server.clinic.dto.Treatment;
import io.camunda.server.clinic.repository.LabOrderRepository;
import io.camunda.server.clinic.repository.TreatmentRepository;
import io.camunda.server.clinic.validation.WorkflowConflictException;
import org.camunda.bpm.engine.RuntimeService;
import org.camunda.bpm.engine.runtime.MessageCorrelationBuilder;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;

import java.util.Optional;

import static org.junit.jupiter.api.Assertions.*;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.Mockito.*;

class LabOrderServiceTest {
    private LabOrderRepository orders;
    private TreatmentRepository treatments;
    private RuntimeService runtime;
    private LabOrderService service;

    @BeforeEach
    void setUp() {
        orders = mock(LabOrderRepository.class);
        treatments = mock(TreatmentRepository.class);
        runtime = mock(RuntimeService.class);
        service = new LabOrderService(orders, treatments, runtime);
    }

    private Treatment confirmed(String type) {
        Treatment treatment = new Treatment();
        treatment.setId(42L);
        treatment.setUserId(7L);
        treatment.setType(type);
        treatment.setStatus(Treatment.AppointmentStatus.CONFIRMED);
        return treatment;
    }

    private LabOrder queued() {
        LabOrder result = new LabOrder();
        result.setOrderId("550e8400-e29b-41d4-a716-446655440000");
        result.setTreatmentId(42L);
        result.setTreatmentType("Teeth Whitening");
        result.setStatus(LabOrder.Status.QUEUED);
        return result;
    }

    @Test
    void persistsRequestWithoutInventingProductSku() {
        when(orders.findByTreatmentId(42L)).thenReturn(Optional.empty());
        when(treatments.findById(42L)).thenReturn(Optional.of(confirmed("Teeth Whitening")));
        when(orders.save(any(LabOrder.class))).thenAnswer(call -> call.getArgument(0));
        LabOrder result = service.requestForTreatment(42L);
        assertEquals(42L, result.getTreatmentId());
        assertEquals("Teeth Whitening", result.getTreatmentType());
        assertNull(result.getProductId(), "There is no product catalogue in the repository");
        assertEquals(LabOrder.Status.QUEUED, result.getStatus());
        assertNotNull(result.getOrderId());
        verify(orders, times(1)).save(any(LabOrder.class));
    }

    @Test
    void repeatedWorkflowExecutionKeepsSameOrderIdentity() {
        LabOrder saved = queued();
        when(orders.findByTreatmentId(42L)).thenReturn(Optional.of(saved));
        assertSame(saved, service.requestForTreatment(42L));
        verifyNoInteractions(treatments);
        verify(orders, never()).save(any(LabOrder.class));
    }

    @Test
    void routineAndCancelledTreatmentsCannotRequestProducts() {
        when(orders.findByTreatmentId(42L)).thenReturn(Optional.empty());
        when(treatments.findById(42L)).thenReturn(Optional.of(confirmed("Routine Check Up / Consultancy")));
        assertThrows(WorkflowConflictException.class, () -> service.requestForTreatment(42L));
        Treatment cancelled = confirmed("Teeth Whitening");
        cancelled.setStatus(Treatment.AppointmentStatus.CANCELED);
        when(treatments.findById(42L)).thenReturn(Optional.of(cancelled));
        assertThrows(WorkflowConflictException.class, () -> service.requestForTreatment(42L));
        verify(orders, never()).save(any(LabOrder.class));
    }

    @Test
    void consumerPassesPersistedCorrelationFieldsToCamunda() {
        LabOrder order = queued();
        when(orders.findLockedByOrderId(order.getOrderId())).thenReturn(Optional.of(order));
        MessageCorrelationBuilder builder = mock(MessageCorrelationBuilder.class);
        when(runtime.createMessageCorrelation("LabProcessStartMessage")).thenReturn(builder);
        when(builder.setVariable(anyString(), any())).thenReturn(builder);

        service.processReceivedEvent(new LabOrderEvent(order.getOrderId(), 42L, "Teeth Whitening"));

        verify(builder).setVariable("orderId", order.getOrderId());
        verify(builder).setVariable("treatmentId", 42L);
        verify(builder).setVariable("treatmentType", "Teeth Whitening");
        verify(builder, times(1)).correlateStartMessage();
        assertEquals(LabOrder.Status.PROCESSING, order.getStatus());
    }

    @Test
    void duplicateCompletedEventDoesNotStartAnotherProcess() {
        LabOrder order = queued();
        order.setStatus(LabOrder.Status.LAB_WORKFLOW_COMPLETED);
        when(orders.findLockedByOrderId(order.getOrderId())).thenReturn(Optional.of(order));
        service.processReceivedEvent(new LabOrderEvent(order.getOrderId(), 42L, "Teeth Whitening"));
        verifyNoInteractions(runtime);
    }

    @Test
    void mismatchedOrderDescriptionIsRejectedBeforeCorrelation() {
        LabOrder order = queued();
        when(orders.findLockedByOrderId(order.getOrderId())).thenReturn(Optional.of(order));
        assertThrows(IllegalArgumentException.class,
                () -> service.processReceivedEvent(new LabOrderEvent(order.getOrderId(), 42L, "Other")));
        verifyNoInteractions(runtime);
    }

    @Test
    void publisherAckDoesNotRegressAlreadyCompletedState() {
        LabOrder order = queued();
        order.setStatus(LabOrder.Status.LAB_WORKFLOW_COMPLETED);
        when(orders.findLockedByOrderId(order.getOrderId())).thenReturn(Optional.of(order));
        service.acknowledgePublished(order.getOrderId());
        assertEquals(LabOrder.Status.LAB_WORKFLOW_COMPLETED, order.getStatus());
    }

    @Test
    void completionMarksSimulationNotPhysicalDelivery() {
        LabOrder order = queued();
        order.setStatus(LabOrder.Status.PROCESSING);
        when(orders.findLockedByOrderId(order.getOrderId())).thenReturn(Optional.of(order));
        service.completeSimulatedLabWorkflow(order.getOrderId());
        assertEquals(LabOrder.Status.LAB_WORKFLOW_COMPLETED, order.getStatus());
        assertNotNull(order.getCompletedAt());
    }
}
