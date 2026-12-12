package io.camunda.server.clinic.dto;

import java.math.BigDecimal;
import java.time.Instant;

/** Provisional, read-only checkout document. Not a tax invoice. */
public record ClinicInvoiceView(
        Long id, Long treatmentId, String treatmentType, String currency,
        BigDecimal subtotal, BigDecimal discountRate, BigDecimal discountAmount,
        BigDecimal total, String status, Instant createdAt) {
    public static ClinicInvoiceView from(ClinicInvoice item) {
        return new ClinicInvoiceView(item.getId(), item.getTreatmentId(),
                item.getTreatmentType(), item.getCurrency(), item.getSubtotal(),
                item.getDiscountRate(), item.getDiscountAmount(), item.getTotal(),
                item.getStatus().name(), item.getCreatedAt());
    }
}
