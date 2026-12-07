package io.camunda.server.clinic.delegate;

import io.camunda.server.clinic.dto.ClinicInvoice;
import io.camunda.server.clinic.service.ClinicInvoiceService;
import org.camunda.bpm.engine.delegate.DelegateExecution;
import org.junit.jupiter.api.Test;

import java.math.BigDecimal;

import static org.junit.jupiter.api.Assertions.assertThrows;
import static org.mockito.Mockito.*;

class CheckOutTest {
    @Test
    void publishesLegacyDiscountVariableAndDraftReference() {
        ClinicInvoiceService service = mock(ClinicInvoiceService.class);
        DelegateExecution execution = mock(DelegateExecution.class);
        ClinicInvoice invoice = mock(ClinicInvoice.class);
        when(execution.getVariable("treatmentId")).thenReturn(42L);
        when(service.createDraftAtCheckout(42L)).thenReturn(invoice);
        when(invoice.getTotal()).thenReturn(new BigDecimal("27.00"));
        when(invoice.getId()).thenReturn(77L);
        when(invoice.getStatus()).thenReturn(ClinicInvoice.Status.DRAFT);

        new CheckOut(service).execute(execution);

        verify(execution).setVariable("discountedAmount", 27.0);
        verify(execution).setVariable("checkoutDraftId", 77L);
        verify(execution).setVariable("checkoutDraftStatus", "DRAFT");
    }

    @Test
    void refusesToInvoiceWithoutWorkflowTreatmentIdentity() {
        ClinicInvoiceService service = mock(ClinicInvoiceService.class);
        DelegateExecution execution = mock(DelegateExecution.class);
        assertThrows(IllegalStateException.class, () -> new CheckOut(service).execute(execution));
        verifyNoInteractions(service);
    }
}
