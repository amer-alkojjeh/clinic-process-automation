package io.camunda.client.clinic.dto;

import java.time.Instant;

public record PatientNotificationView(
        Long id, Long treatmentId, String kind, String message,
        Instant createdAt, Instant readAt) {}
