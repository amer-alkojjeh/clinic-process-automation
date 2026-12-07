package io.camunda.client.clinic.config;

import io.camunda.client.clinic.dto.ApiResponse;
import io.camunda.client.clinic.dto.User;
import io.camunda.client.clinic.service.UserService;
import org.junit.jupiter.api.Test;
import org.springframework.http.ResponseEntity;
import org.springframework.security.authentication.AuthenticationServiceException;
import org.springframework.security.authentication.BadCredentialsException;
import org.springframework.security.authentication.UsernamePasswordAuthenticationToken;
import reactor.core.publisher.Mono;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertInstanceOf;
import static org.junit.jupiter.api.Assertions.assertThrows;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.verifyNoInteractions;
import static org.mockito.Mockito.when;

class ClinicAuthenticationProviderTest {

    private ClinicAuthenticationProvider provider(UserService service) {
        return new ClinicAuthenticationProvider(service, "clinic", "staff-secret");
    }

    @Test
    void authenticatesPatientAndReturnsOnlyNonSensitivePrincipalData() {
        UserService service = mock(UserService.class);
        User backendUser = new User("patient@example.invalid", "Patient", "$2b$hash", "123456");
        backendUser.setId(42L);
        when(service.loginUser(any(User.class))).thenReturn(Mono.just(ResponseEntity.ok(
                new ApiResponse<>("login succeed", "patient-process-1", backendUser))));

        var result = provider(service).authenticate(
                new UsernamePasswordAuthenticationToken("patient@example.invalid", "patient-secret"));

        PatientPrincipal principal = assertInstanceOf(PatientPrincipal.class, result.getPrincipal());
        assertEquals(42L, principal.id());
        assertEquals("patient@example.invalid", principal.getUsername());
        assertEquals("Patient", principal.userName());
        assertEquals("ROLE_PATIENT", result.getAuthorities().iterator().next().getAuthority());
        assertEquals(null, principal.getPassword());
    }

    @Test
    void authenticatesConfiguredClinicStaffWithoutCallingPatientBackend() {
        UserService service = mock(UserService.class);
        var result = provider(service).authenticate(
                new UsernamePasswordAuthenticationToken("clinic", "staff-secret"));

        assertEquals("clinic", result.getPrincipal());
        assertEquals("ROLE_CLINIC_STAFF", result.getAuthorities().iterator().next().getAuthority());
        verifyNoInteractions(service);
    }

    @Test
    void rejectsIncorrectPatientCredentials() {
        UserService service = mock(UserService.class);
        when(service.loginUser(any(User.class)))
                .thenReturn(Mono.error(new BadCredentialsException("Invalid credentials")));

        assertThrows(BadCredentialsException.class, () -> provider(service).authenticate(
                new UsernamePasswordAuthenticationToken("patient@example.invalid", "wrong")));
    }

    @Test
    void reportsBackendUnavailableSeparatelyFromInvalidCredentials() {
        UserService service = mock(UserService.class);
        when(service.loginUser(any(User.class)))
                .thenReturn(Mono.error(new IllegalStateException("Connection refused")));

        assertThrows(AuthenticationServiceException.class, () -> provider(service).authenticate(
                new UsernamePasswordAuthenticationToken("patient@example.invalid", "secret")));
    }
}
