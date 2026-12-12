package io.camunda.server.clinic.dto;

import jakarta.persistence.Column;
import jakarta.persistence.Entity;
import jakarta.persistence.GeneratedValue;
import jakarta.persistence.GenerationType;
import jakarta.persistence.Id;
import jakarta.persistence.PrePersist;
import jakarta.persistence.Table;
import java.time.Instant;

@Entity
@Table(name = "clinic_audit_events")
public class ClinicAuditEvent {

    @Id
    @GeneratedValue(strategy = GenerationType.IDENTITY)
    private Long id;

    @Column(name = "occurred_at", nullable = false, updatable = false)
    private Instant occurredAt;

    @Column(name = "actor_staff_id", nullable = false, updatable = false)
    private Long actorStaffId;

    @Column(name = "actor_username", nullable = false, length = 80, updatable = false)
    private String actorUsername;

    @Column(name = "actor_role", nullable = false, length = 24, updatable = false)
    private String actorRole;

    @Column(nullable = false, length = 64, updatable = false)
    private String action;

    @Column(name = "target_type", nullable = false, length = 32, updatable = false)
    private String targetType;

    @Column(name = "target_id", nullable = false, updatable = false)
    private Long targetId;

    @Column(nullable = false, length = 16, updatable = false)
    private String outcome;

    @PrePersist
    void assignTimestamp() {
        if (occurredAt == null) {
            occurredAt = Instant.now();
        }
    }

    public Long getId() { return id; }
    public Instant getOccurredAt() { return occurredAt; }
    public Long getActorStaffId() { return actorStaffId; }
    public String getActorUsername() { return actorUsername; }
    public String getActorRole() { return actorRole; }
    public String getAction() { return action; }
    public String getTargetType() { return targetType; }
    public Long getTargetId() { return targetId; }
    public String getOutcome() { return outcome; }

    public void setActorStaffId(Long value) { actorStaffId = value; }
    public void setActorUsername(String value) { actorUsername = value; }
    public void setActorRole(String value) { actorRole = value; }
    public void setAction(String value) { action = value; }
    public void setTargetType(String value) { targetType = value; }
    public void setTargetId(Long value) { targetId = value; }
    public void setOutcome(String value) { outcome = value; }
}
