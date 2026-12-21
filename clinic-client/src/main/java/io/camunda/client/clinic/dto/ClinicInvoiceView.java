package io.camunda.client.clinic.dto;

import java.math.BigDecimal;
import java.time.Instant;

public record ClinicInvoiceView(
        Long id, Long treatmentId, String treatmentType, String currency,
        BigDecimal subtotal, BigDecimal discountRate, BigDecimal discountAmount,
        BigDecimal total, String status, Instant createdAt) { }
