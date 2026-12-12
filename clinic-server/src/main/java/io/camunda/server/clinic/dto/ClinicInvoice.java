package io.camunda.server.clinic.dto;

import jakarta.persistence.*;
import java.math.BigDecimal;
import java.time.Instant;

@Entity
@Table(name = "clinic_invoices",
        uniqueConstraints = @UniqueConstraint(
                name = "uk_clinic_invoices_treatment", columnNames = "treatment_id"))
public class ClinicInvoice {
    public enum Status { DRAFT }

    @Id
    @GeneratedValue(strategy = GenerationType.IDENTITY)
    private Long id;
    @Column(name = "treatment_id", nullable = false)
    private Long treatmentId;
    @Column(name = "patient_id", nullable = false)
    private Long patientId;
    @Column(name = "treatment_type", nullable = false)
    private String treatmentType;
    @Column(nullable = false, length = 3)
    private String currency;
    @Column(nullable = false, precision = 12, scale = 2)
    private BigDecimal subtotal;
    @Column(name = "discount_rate", nullable = false, precision = 5, scale = 4)
    private BigDecimal discountRate;
    @Column(name = "discount_amount", nullable = false, precision = 12, scale = 2)
    private BigDecimal discountAmount;
    @Column(nullable = false, precision = 12, scale = 2)
    private BigDecimal total;
    @Enumerated(EnumType.STRING)
    @Column(nullable = false, length = 16)
    private Status status;
    @Column(name = "created_at", nullable = false, updatable = false)
    private Instant createdAt;

    @PrePersist
    void assignTime() { if (createdAt == null) createdAt = Instant.now(); }

    public Long getId() { return id; }
    public Long getTreatmentId() { return treatmentId; }
    public void setTreatmentId(Long value) { treatmentId = value; }
    public Long getPatientId() { return patientId; }
    public void setPatientId(Long value) { patientId = value; }
    public String getTreatmentType() { return treatmentType; }
    public void setTreatmentType(String value) { treatmentType = value; }
    public String getCurrency() { return currency; }
    public void setCurrency(String value) { currency = value; }
    public BigDecimal getSubtotal() { return subtotal; }
    public void setSubtotal(BigDecimal value) { subtotal = value; }
    public BigDecimal getDiscountRate() { return discountRate; }
    public void setDiscountRate(BigDecimal value) { discountRate = value; }
    public BigDecimal getDiscountAmount() { return discountAmount; }
    public void setDiscountAmount(BigDecimal value) { discountAmount = value; }
    public BigDecimal getTotal() { return total; }
    public void setTotal(BigDecimal value) { total = value; }
    public Status getStatus() { return status; }
    public void setStatus(Status value) { status = value; }
    public Instant getCreatedAt() { return createdAt; }
    public void setCreatedAt(Instant value) { createdAt = value; }
}
