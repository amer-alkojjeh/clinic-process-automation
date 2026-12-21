package io.camunda.client.clinic.dto;

import java.time.LocalDateTime;

public record ClinicStaffAccountView(
        Long id,
        String username,
        String displayName,
        String role,
        boolean enabled,
        LocalDateTime createdAt
) {}
