package io.camunda.server.clinic.dto;

import java.time.Instant;

/** Patient-facing messages contain no diagnosis, notes or email addresses. */
public record PatientNotificationView(
        Long id, Long treatmentId, String kind, String message,
        Instant createdAt, Instant readAt) {
    public static PatientNotificationView from(PatientNotification value) {
        String text = switch (value.getKind()) {
            case CLINIC_DECISION_AVAILABLE -> "A clinic decision is ready to review.";
            case FEEDBACK_AVAILABLE -> "Feedback is now available for your treatment.";
        };
        return new PatientNotificationView(
                value.getId(), value.getTreatmentId(), value.getKind().name(),
                text, value.getCreatedAt(), value.getReadAt());
    }
}
