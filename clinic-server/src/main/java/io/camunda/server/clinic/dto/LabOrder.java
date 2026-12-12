package io.camunda.server.clinic.dto;

import jakarta.persistence.Column;
import jakarta.persistence.Entity;
import jakarta.persistence.EnumType;
import jakarta.persistence.Enumerated;
import jakarta.persistence.Id;
import jakarta.persistence.PrePersist;
import jakarta.persistence.Table;
import jakarta.persistence.Version;

import java.time.Instant;

@Entity
@Table(name = "lab_orders")
public class LabOrder {
    public enum Status { QUEUED, PUBLISHED, PROCESSING, LAB_WORKFLOW_COMPLETED }

    @Id
    @Column(name = "order_id", length = 36)
    private String orderId;
    @Column(name = "treatment_id", nullable = false, unique = true)
    private Long treatmentId;
    @Column(name = "treatment_type", nullable = false)
    private String treatmentType;
    // Unspecified until a product catalogue or clinician-provided specification exists.
    @Column(name = "product_id")
    private String productId;
    @Enumerated(EnumType.STRING)
    @Column(nullable = false, length = 32)
    private Status status;
    @Column(name = "created_at", nullable = false, updatable = false)
    private Instant createdAt;
    @Column(name = "published_at")
    private Instant publishedAt;
    @Column(name = "completed_at")
    private Instant completedAt;
    @Version
    @Column(nullable = false)
    private Long version;

    @PrePersist
    void assignCreationTime() { if (createdAt == null) createdAt = Instant.now(); }

    public String getOrderId() { return orderId; }
    public void setOrderId(String value) { orderId = value; }
    public Long getTreatmentId() { return treatmentId; }
    public void setTreatmentId(Long value) { treatmentId = value; }
    public String getTreatmentType() { return treatmentType; }
    public void setTreatmentType(String value) { treatmentType = value; }
    public String getProductId() { return productId; }
    public void setProductId(String value) { productId = value; }
    public Status getStatus() { return status; }
    public void setStatus(Status value) { status = value; }
    public Instant getCreatedAt() { return createdAt; }
    public void setCreatedAt(Instant value) { createdAt = value; }
    public Instant getPublishedAt() { return publishedAt; }
    public void setPublishedAt(Instant value) { publishedAt = value; }
    public Instant getCompletedAt() { return completedAt; }
    public void setCompletedAt(Instant value) { completedAt = value; }
    public Long getVersion() { return version; }
    public void setVersion(Long value) { version = value; }
}
