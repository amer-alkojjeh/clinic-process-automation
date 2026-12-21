package io.camunda.server.clinic.service;

import io.camunda.server.clinic.dto.ClinicAuditEvent;
import io.camunda.server.clinic.dto.ClinicStaffAccount;
import io.camunda.server.clinic.dto.ClinicStaffRole;
import io.camunda.server.clinic.repository.ClinicAuditEventRepository;
import io.camunda.server.clinic.repository.ClinicStaffRepository;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.springframework.http.HttpStatus;
import org.springframework.web.server.ResponseStatusException;

import java.util.Optional;

import static org.junit.jupiter.api.Assertions.*;
import static org.mockito.ArgumentMatchers.argThat;
import static org.mockito.Mockito.*;

class ClinicAuditServiceTest {
    private ClinicStaffRepository staffRepository;
    private ClinicAuditEventRepository auditRepository;
    private ClinicAuditService service;

    @BeforeEach
    void setUp() {
        staffRepository = mock(ClinicStaffRepository.class);
        auditRepository = mock(ClinicAuditEventRepository.class);
        service = new ClinicAuditService(staffRepository, auditRepository);
    }

    private ClinicStaffAccount account(long id, ClinicStaffRole role, boolean enabled) {
        ClinicStaffAccount result = new ClinicStaffAccount();
        result.setId(id);
        result.setUsername("clinic.user");
        result.setDisplayName("Clinic User");
        result.setRole(role);
        result.setEnabled(enabled);
        return result;
    }

    @Test
    void missingActorIsForbidden() {
        ResponseStatusException error = assertThrows(ResponseStatusException.class,
                () -> service.requireActiveStaff(null));
        assertEquals(HttpStatus.FORBIDDEN, error.getStatusCode());
        verifyNoInteractions(staffRepository);
    }

    @Test
    void disabledStaffIsForbidden() {
        when(staffRepository.findById(12L))
                .thenReturn(Optional.of(account(12L, ClinicStaffRole.CLINIC_STAFF, false)));
        ResponseStatusException error = assertThrows(ResponseStatusException.class,
                () -> service.requireActiveStaff(12L));
        assertEquals(HttpStatus.FORBIDDEN, error.getStatusCode());
    }

    @Test
    void ordinaryStaffCannotManageStaffAccounts() {
        when(staffRepository.findById(12L))
                .thenReturn(Optional.of(account(12L, ClinicStaffRole.CLINIC_STAFF, true)));
        ResponseStatusException error = assertThrows(ResponseStatusException.class,
                () -> service.requireAdministrator(12L));
        assertEquals(HttpStatus.FORBIDDEN, error.getStatusCode());
    }

    @Test
    void recordsSuccessWithPersistedActorIdentity() {
        ClinicStaffAccount administrator = account(1L, ClinicStaffRole.CLINIC_ADMIN, true);
        when(staffRepository.findById(1L)).thenReturn(Optional.of(administrator));
        assertSame(administrator, service.requireAdministrator(1L));
        service.recordSuccess(administrator, "STAFF_ACCOUNT_CREATED", "CLINIC_STAFF", 12L);
        verify(auditRepository).save(argThat(event ->
                event.getActorStaffId().equals(1L)
                        && "clinic.user".equals(event.getActorUsername())
                        && "CLINIC_ADMIN".equals(event.getActorRole())
                        && "STAFF_ACCOUNT_CREATED".equals(event.getAction())
                        && "CLINIC_STAFF".equals(event.getTargetType())
                        && event.getTargetId().equals(12L)
                        && "SUCCESS".equals(event.getOutcome())));
    }

    @Test
    void missingStaffAccountIsForbidden() {
        when(staffRepository.findById(999L)).thenReturn(Optional.empty());
        ResponseStatusException error = assertThrows(ResponseStatusException.class,
                () -> service.requireActiveStaff(999L));
        assertEquals(HttpStatus.FORBIDDEN, error.getStatusCode());
    }
}
