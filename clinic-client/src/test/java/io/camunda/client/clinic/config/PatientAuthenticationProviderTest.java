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

import static org.junit.jupiter.api.Assertions.*;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.Mockito.*;

class PatientAuthenticationProviderTest {

    @Test
    void authenticatesPatientAndReturnsOnlyNonSensitivePrincipalData() {
        UserService service = mock(UserService.class);
        User backendUser = new User("patient@example.invalid", "Patient", "$2b$hash", "123456");
        backendUser.setId(42L);
        when(service.loginUser(any(User.class))).thenReturn(Mono.just(ResponseEntity.ok(
                new ApiResponse<>("login succeed", "patient-process-1", backendUser))));

        var result = new PatientAuthenticationProvider(service).authenticate(
                new UsernamePasswordAuthenticationToken("patient@example.invalid", "patient-secret"));

        PatientPrincipal principal = assertInstanceOf(PatientPrincipal.class, result.getPrincipal());
        assertEquals(42L, principal.id());
        assertEquals("patient@example.invalid", principal.getUsername());
        assertEquals("Patient", principal.userName());
        assertEquals("ROLE_PATIENT", result.getAuthorities().iterator().next().getAuthority());
        assertNull(principal.getPassword());
    }

    @Test
    void rejectsIncorrectPatientCredentials() {
        UserService service = mock(UserService.class);
        when(service.loginUser(any(User.class)))
                .thenReturn(Mono.error(new BadCredentialsException("Invalid credentials")));

        assertThrows(BadCredentialsException.class, () ->
                new PatientAuthenticationProvider(service).authenticate(
                        new UsernamePasswordAuthenticationToken("patient@example.invalid", "wrong")));
    }

    @Test
    void reportsBackendUnavailableSeparatelyFromInvalidCredentials() {
        UserService service = mock(UserService.class);
        when(service.loginUser(any(User.class)))
                .thenReturn(Mono.error(new IllegalStateException("Connection refused")));

        assertThrows(AuthenticationServiceException.class, () ->
                new PatientAuthenticationProvider(service).authenticate(
                        new UsernamePasswordAuthenticationToken("patient@example.invalid", "secret")));
    }
}
