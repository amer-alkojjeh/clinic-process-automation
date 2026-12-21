package io.camunda.server.clinic.dto;

import java.time.LocalDateTime;

public record ClinicStaffAccountView(
        Long id,
        String username,
        String displayName,
        ClinicStaffRole role,
        boolean enabled,
        LocalDateTime createdAt
) {
    public static ClinicStaffAccountView from(ClinicStaffAccount account) {
        return new ClinicStaffAccountView(
                account.getId(),
                account.getUsername(),
                account.getDisplayName(),
                account.getRole(),
                account.isEnabled(),
                account.getCreatedAt()
        );
    }
}
