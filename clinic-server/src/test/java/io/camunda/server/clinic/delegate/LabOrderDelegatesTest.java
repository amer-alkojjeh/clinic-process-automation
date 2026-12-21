package io.camunda.server.clinic.delegate;

import io.camunda.server.clinic.dto.LabOrder;
import io.camunda.server.clinic.service.LabOrderService;
import org.camunda.bpm.engine.delegate.DelegateExecution;
import org.junit.jupiter.api.Test;

import static org.junit.jupiter.api.Assertions.assertThrows;
import static org.mockito.Mockito.*;

class LabOrderDelegatesTest {
    @Test
    void orderDelegateReusesPersistedOrderId() {
        LabOrderService service = mock(LabOrderService.class);
        DelegateExecution execution = mock(DelegateExecution.class);
        LabOrder order = new LabOrder();
        order.setOrderId("550e8400-e29b-41d4-a716-446655440000");
        when(execution.getVariable("treatmentId")).thenReturn(123L);
        when(service.requestForTreatment(123L)).thenReturn(order);

        new OrderProducts(service).execute(execution);

        verify(execution).setVariable("orderId", order.getOrderId());
        // A laboratory order must not silently reopen a confirmed clinic appointment.
        verify(execution).setVariable("cancelled", false);
    }

    @Test
    void orderDelegateRejectsMissingTreatmentId() {
        LabOrderService service = mock(LabOrderService.class);
        DelegateExecution execution = mock(DelegateExecution.class);
        assertThrows(IllegalStateException.class, () -> new OrderProducts(service).execute(execution));
        verifyNoInteractions(service);
    }

    @Test
    void laboratoryDelegateRecordsCompletionOnly() {
        LabOrderService service = mock(LabOrderService.class);
        DelegateExecution execution = mock(DelegateExecution.class);
        when(execution.getVariable("orderId")).thenReturn("order-123");

        new SendProducts(service).execute(execution);

        verify(service).completeSimulatedLabWorkflow("order-123");
    }

    @Test
    void completionRejectsMissingOrderId() {
        LabOrderService service = mock(LabOrderService.class);
        DelegateExecution execution = mock(DelegateExecution.class);
        assertThrows(IllegalStateException.class, () -> new SendProducts(service).execute(execution));
        verifyNoInteractions(service);
    }
}
