package io.camunda.server.clinic.dto;

import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.Size;

public record ClinicStaffCreateRequest(
        @NotBlank @Size(min = 3, max = 80) String username,
        @NotBlank @Size(min = 2, max = 120) String displayName,
        @NotBlank @Size(min = 12, max = 72) String password
) {}
