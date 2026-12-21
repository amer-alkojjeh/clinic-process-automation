package io.camunda.server.clinic.dto;

import jakarta.persistence.Column;
import jakarta.persistence.Entity;
import jakarta.persistence.EnumType;
import jakarta.persistence.Enumerated;
import jakarta.persistence.GeneratedValue;
import jakarta.persistence.GenerationType;
import jakarta.persistence.Id;
import jakarta.persistence.PrePersist;
import jakarta.persistence.Table;
import jakarta.persistence.UniqueConstraint;
import java.time.Instant;

@Entity
@Table(name = "patient_notifications",
        uniqueConstraints = @UniqueConstraint(
                name = "uk_patient_notification_treatment_kind",
                columnNames = {"treatment_id", "kind"}))
public class PatientNotification {
    public enum Kind { CLINIC_DECISION_AVAILABLE, FEEDBACK_AVAILABLE }
    public enum EmailStatus { NOT_REQUESTED, PENDING, SENT, FAILED }

    @Id
    @GeneratedValue(strategy = GenerationType.IDENTITY)
    private Long id;
    @Column(name = "patient_id", nullable = false)
    private Long patientId;
    @Column(name = "treatment_id", nullable = false)
    private Long treatmentId;
    @Enumerated(EnumType.STRING)
    @Column(nullable = false, length = 32)
    private Kind kind;
    @Column(name = "created_at", nullable = false, updatable = false)
    private Instant createdAt;
    @Column(name = "read_at")
    private Instant readAt;
    @Enumerated(EnumType.STRING)
    @Column(name = "email_status", nullable = false, length = 16)
    private EmailStatus emailStatus;
    @Column(name = "email_attempts", nullable = false)
    private int emailAttempts;
    @Column(name = "email_next_attempt_at")
    private Instant emailNextAttemptAt;
    @Column(name = "email_sent_at")
    private Instant emailSentAt;

    @PrePersist
    void assignCreatedAt() {
        if (createdAt == null) createdAt = Instant.now();
    }

    public Long getId() { return id; }
    public Long getPatientId() { return patientId; }
    public void setPatientId(Long value) { patientId = value; }
    public Long getTreatmentId() { return treatmentId; }
    public void setTreatmentId(Long value) { treatmentId = value; }
    public Kind getKind() { return kind; }
    public void setKind(Kind value) { kind = value; }
    public Instant getCreatedAt() { return createdAt; }
    public void setCreatedAt(Instant value) { createdAt = value; }
    public Instant getReadAt() { return readAt; }
    public void setReadAt(Instant value) { readAt = value; }
    public EmailStatus getEmailStatus() { return emailStatus; }
    public void setEmailStatus(EmailStatus value) { emailStatus = value; }
    public int getEmailAttempts() { return emailAttempts; }
    public void setEmailAttempts(int value) { emailAttempts = value; }
    public Instant getEmailNextAttemptAt() { return emailNextAttemptAt; }
    public void setEmailNextAttemptAt(Instant value) { emailNextAttemptAt = value; }
    public Instant getEmailSentAt() { return emailSentAt; }
    public void setEmailSentAt(Instant value) { emailSentAt = value; }
}
