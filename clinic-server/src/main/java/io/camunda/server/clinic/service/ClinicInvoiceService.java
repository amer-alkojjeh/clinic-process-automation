package io.camunda.server.clinic.service;

import io.camunda.server.clinic.dto.ClinicInvoice;
import io.camunda.server.clinic.dto.Treatment;
import io.camunda.server.clinic.repository.ClinicInvoiceRepository;
import io.camunda.server.clinic.repository.TreatmentRepository;
import io.camunda.server.clinic.validation.ResourceNotFoundException;
import io.camunda.server.clinic.validation.WorkflowConflictException;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;
import java.util.Optional;

@Service
public class ClinicInvoiceService {
    private final ClinicInvoiceRepository invoices;
    private final TreatmentRepository treatments;
    private final DemoPricingPolicy pricing;

    public ClinicInvoiceService(ClinicInvoiceRepository invoices, TreatmentRepository treatments,
                                DemoPricingPolicy pricing) {
        this.invoices = invoices;
        this.treatments = treatments;
        this.pricing = pricing;
    }

    @Transactional
    public ClinicInvoice createDraftAtCheckout(Long treatmentId) {
        if (treatmentId == null)
            throw new IllegalArgumentException("A treatment identifier is required for checkout");
        // Preserve the original financial snapshot when a workflow is retried.
        Optional<ClinicInvoice> existing = invoices.findByTreatmentId(treatmentId);
        if (existing.isPresent()) return existing.get();

        Treatment treatment = treatments.findById(treatmentId)
                .orElseThrow(() -> new ResourceNotFoundException("Treatment not found"));
        if (treatment.getStatus() != Treatment.AppointmentStatus.CONFIRMED
                && treatment.getStatus() != Treatment.AppointmentStatus.COMPLETED)
            throw new WorkflowConflictException("Checkout requires a confirmed treatment");
        if (treatment.getUserId() == null || treatment.getType() == null || treatment.getType().isBlank())
            throw new WorkflowConflictException("Checkout requires a patient and treatment type");

        DemoPricingPolicy.Quote quote = pricing.quote();
        ClinicInvoice invoice = new ClinicInvoice();
        invoice.setTreatmentId(treatmentId);
        invoice.setPatientId(treatment.getUserId());
        invoice.setTreatmentType(treatment.getType());
        invoice.setCurrency(quote.currency());
        invoice.setSubtotal(quote.subtotal());
        invoice.setDiscountRate(quote.discountRate());
        invoice.setDiscountAmount(quote.discountAmount());
        invoice.setTotal(quote.total());
        invoice.setStatus(ClinicInvoice.Status.DRAFT);
        return invoices.save(invoice);
    }

    @Transactional(readOnly = true)
    public Optional<ClinicInvoice> findForPatient(Long treatmentId, Long patientId) {
        if (treatmentId == null || patientId == null) return Optional.empty();
        return invoices.findByTreatmentIdAndPatientId(treatmentId, patientId);
    }
}
