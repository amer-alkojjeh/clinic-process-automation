package io.camunda.server.clinic.dto;

import jakarta.validation.constraints.NotNull;

public record PatientResponseRequest(@NotNull Long userId, boolean accepted) {
}
