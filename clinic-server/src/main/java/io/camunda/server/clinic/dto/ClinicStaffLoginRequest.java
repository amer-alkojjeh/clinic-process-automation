package io.camunda.server.clinic.dto;

import jakarta.validation.constraints.NotBlank;

public record ClinicStaffLoginRequest(
        @NotBlank String username,
        @NotBlank String password
) {}
