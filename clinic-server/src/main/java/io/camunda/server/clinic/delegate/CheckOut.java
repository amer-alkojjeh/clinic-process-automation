package io.camunda.server.clinic.delegate;

import io.camunda.server.clinic.dto.ClinicInvoice;
import io.camunda.server.clinic.service.ClinicInvoiceService;
import org.camunda.bpm.engine.delegate.DelegateExecution;
import org.camunda.bpm.engine.delegate.JavaDelegate;
import org.springframework.stereotype.Component;

/** Prepares a durable demo draft. No payment is attempted. */
@Component("checkoutDelegate")
public class CheckOut implements JavaDelegate {
    private final ClinicInvoiceService invoices;
    public CheckOut(ClinicInvoiceService invoices) { this.invoices = invoices; }

    @Override
    public void execute(DelegateExecution execution) {
        Object rawId = execution.getVariable("treatmentId");
        if (!(rawId instanceof Number number))
            throw new IllegalStateException("Clinic checkout requires treatmentId process variable");

        ClinicInvoice draft = invoices.createDraftAtCheckout(number.longValue());
        // Retain original process-variable compatibility.
        execution.setVariable("discountedAmount", draft.getTotal().doubleValue());
        execution.setVariable("checkoutDraftId", draft.getId());
        execution.setVariable("checkoutDraftStatus", draft.getStatus().name());
    }
}
