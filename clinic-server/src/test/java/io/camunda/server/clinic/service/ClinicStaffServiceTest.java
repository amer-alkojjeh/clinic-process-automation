package io.camunda.server.clinic.service;

import io.camunda.server.clinic.dto.*;
import io.camunda.server.clinic.repository.ClinicStaffRepository;
import io.camunda.server.clinic.validation.ResourceNotFoundException;
import io.camunda.server.clinic.validation.WorkflowConflictException;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.springframework.security.crypto.bcrypt.BCryptPasswordEncoder;
import org.springframework.security.crypto.password.PasswordEncoder;

import java.util.Optional;

import static org.junit.jupiter.api.Assertions.*;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.Mockito.*;

class ClinicStaffServiceTest {

    private ClinicStaffRepository repository;
    private PasswordEncoder encoder;
    private ClinicStaffService service;

    @BeforeEach
    void setUp() {
        repository = mock(ClinicStaffRepository.class);
        encoder = new BCryptPasswordEncoder();
        service = new ClinicStaffService(repository, encoder);
    }

    @Test
    void createsStaffWithBcryptPasswordAndStaffRole() {
        when(repository.findByUsernameIgnoreCase("dental.assistant")).thenReturn(Optional.empty());
        when(repository.save(any(ClinicStaffAccount.class))).thenAnswer(invocation -> {
            ClinicStaffAccount account = invocation.getArgument(0);
            account.setId(12L);
            return account;
        });

        ClinicStaffAccountView created = service.createStaffAccount(
                new ClinicStaffCreateRequest("Dental.Assistant", "Dental Assistant", "a-strong-password-123"));

        assertEquals("dental.assistant", created.username());
        assertEquals(ClinicStaffRole.CLINIC_STAFF, created.role());
        assertTrue(created.enabled());
        verify(repository).save(argThat(account ->
                account.getRole() == ClinicStaffRole.CLINIC_STAFF
                        && encoder.matches("a-strong-password-123", account.getPasswordHash())));
    }

    @Test
    void rejectsDuplicateUsernamesIgnoringCase() {
        ClinicStaffAccount existing = account("dental.assistant", ClinicStaffRole.CLINIC_STAFF, true);
        when(repository.findByUsernameIgnoreCase("dental.assistant")).thenReturn(Optional.of(existing));

        assertThrows(WorkflowConflictException.class, () -> service.createStaffAccount(
                new ClinicStaffCreateRequest("Dental.Assistant", "Duplicate", "a-strong-password-123")));
        verify(repository, never()).save(any());
    }

    @Test
    void onlyEnabledStaffWithCorrectPasswordCanAuthenticate() {
        ClinicStaffAccount account = account("dental.assistant", ClinicStaffRole.CLINIC_STAFF, true);
        account.setPasswordHash(encoder.encode("a-strong-password-123"));
        when(repository.findByUsernameIgnoreCase("dental.assistant")).thenReturn(Optional.of(account));

        assertTrue(service.authenticate("DENTAL.ASSISTANT", "a-strong-password-123").isPresent());
        assertTrue(service.authenticate("dental.assistant", "incorrect-password").isEmpty());
    }

    @Test
    void disabledStaffCannotAuthenticate() {
        ClinicStaffAccount account = account("dental.assistant", ClinicStaffRole.CLINIC_STAFF, false);
        account.setPasswordHash(encoder.encode("a-strong-password-123"));
        when(repository.findByUsernameIgnoreCase("dental.assistant")).thenReturn(Optional.of(account));

        assertTrue(service.authenticate("dental.assistant", "a-strong-password-123").isEmpty());
    }

    @Test
    void administratorBootstrapIsIdempotentAndDoesNotResetExistingPassword() {
        ClinicStaffAccount existing = account("clinic", ClinicStaffRole.CLINIC_ADMIN, true);
        existing.setPasswordHash("existing-hash");
        when(repository.findByUsernameIgnoreCase("clinic")).thenReturn(Optional.of(existing));

        ClinicStaffAccount returned = service.ensureBootstrapAdministrator("CLINIC", "Changed Name", "new-password");

        assertSame(existing, returned);
        assertEquals("existing-hash", returned.getPasswordHash());
        assertEquals("Clinic Admin", returned.getDisplayName());
        verify(repository, never()).save(any());
    }

    @Test
    void createsBootstrapAdministratorWithAdminRoleWhenMissing() {
        when(repository.findByUsernameIgnoreCase("clinic")).thenReturn(Optional.empty());
        when(repository.save(any(ClinicStaffAccount.class))).thenAnswer(invocation -> invocation.getArgument(0));

        ClinicStaffAccount admin = service.ensureBootstrapAdministrator("Clinic", "Clinic Admin", "a-strong-password-123");

        assertEquals(ClinicStaffRole.CLINIC_ADMIN, admin.getRole());
        assertEquals("clinic", admin.getUsername());
        assertTrue(encoder.matches("a-strong-password-123", admin.getPasswordHash()));
    }

    @Test
    void administratorCannotBeDisabledThroughStaffManagement() {
        ClinicStaffAccount admin = account("clinic", ClinicStaffRole.CLINIC_ADMIN, true);
        when(repository.findById(1L)).thenReturn(Optional.of(admin));

        assertThrows(IllegalArgumentException.class, () -> service.setStaffEnabled(1L, false));
        verify(repository, never()).save(any());
    }

    @Test
    void staffCanBeDisabledAndEnabled() {
        ClinicStaffAccount staff = account("dental.assistant", ClinicStaffRole.CLINIC_STAFF, true);
        when(repository.findById(12L)).thenReturn(Optional.of(staff));
        when(repository.save(staff)).thenReturn(staff);

        assertFalse(service.setStaffEnabled(12L, false).enabled());
        assertFalse(staff.isEnabled());
        assertTrue(service.setStaffEnabled(12L, true).enabled());
    }

    @Test
    void unknownStaffAccountReturnsNotFound() {
        when(repository.findById(999L)).thenReturn(Optional.empty());
        assertThrows(ResourceNotFoundException.class, () -> service.setStaffEnabled(999L, false));
    }

    private ClinicStaffAccount account(String username, ClinicStaffRole role, boolean enabled) {
        ClinicStaffAccount account = new ClinicStaffAccount();
        account.setId(1L);
        account.setUsername(username);
        account.setDisplayName("Clinic Admin");
        account.setPasswordHash("hash");
        account.setRole(role);
        account.setEnabled(enabled);
        return account;
    }
}
