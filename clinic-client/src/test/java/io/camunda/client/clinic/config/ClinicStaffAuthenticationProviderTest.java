package io.camunda.client.clinic.config;

import io.camunda.client.clinic.dto.ClinicStaffAccountView;
import io.camunda.client.clinic.service.UserService;
import org.junit.jupiter.api.Test;
import org.springframework.http.ResponseEntity;
import org.springframework.security.authentication.AuthenticationServiceException;
import org.springframework.security.authentication.BadCredentialsException;
import org.springframework.security.authentication.UsernamePasswordAuthenticationToken;
import reactor.core.publisher.Mono;

import static org.junit.jupiter.api.Assertions.*;
import static org.mockito.Mockito.*;

class ClinicStaffAuthenticationProviderTest {

    @Test
    void authenticatesStaffWithStaffRole() {
        UserService service = mock(UserService.class);
        when(service.authenticateClinicStaff("assistant", "a-strong-password"))
                .thenReturn(Mono.just(ResponseEntity.ok(
                        new ClinicStaffAccountView(7L, "assistant", "Dental Assistant", "CLINIC_STAFF", true, null))));

        var result = new ClinicStaffAuthenticationProvider(service).authenticate(
                new UsernamePasswordAuthenticationToken("assistant", "a-strong-password"));

        ClinicStaffPrincipal principal = assertInstanceOf(ClinicStaffPrincipal.class, result.getPrincipal());
        assertEquals(7L, principal.id());
        assertEquals("assistant", principal.getUsername());
        assertEquals("ROLE_CLINIC_STAFF", result.getAuthorities().iterator().next().getAuthority());
        assertEquals(1, result.getAuthorities().size());
    }

    @Test
    void administratorReceivesBothClinicAuthorities() {
        UserService service = mock(UserService.class);
        when(service.authenticateClinicStaff("clinic", "admin-password"))
                .thenReturn(Mono.just(ResponseEntity.ok(
                        new ClinicStaffAccountView(1L, "clinic", "Clinic Administrator", "CLINIC_ADMIN", true, null))));

        var result = new ClinicStaffAuthenticationProvider(service).authenticate(
                new UsernamePasswordAuthenticationToken("clinic", "admin-password"));

        assertTrue(result.getAuthorities().stream().anyMatch(a -> a.getAuthority().equals("ROLE_CLINIC_ADMIN")));
        assertTrue(result.getAuthorities().stream().anyMatch(a -> a.getAuthority().equals("ROLE_CLINIC_STAFF")));
    }

    @Test
    void disabledOrUnknownAccountIsRejected() {
        UserService service = mock(UserService.class);
        when(service.authenticateClinicStaff("assistant", "password"))
                .thenReturn(Mono.error(new BadCredentialsException("Invalid credentials")));

        assertThrows(BadCredentialsException.class, () ->
                new ClinicStaffAuthenticationProvider(service).authenticate(
                        new UsernamePasswordAuthenticationToken("assistant", "password")));
    }

    @Test
    void backendOutageIsNotReportedAsInvalidCredentials() {
        UserService service = mock(UserService.class);
        when(service.authenticateClinicStaff("assistant", "password"))
                .thenReturn(Mono.error(new IllegalStateException("Connection refused")));

        assertThrows(AuthenticationServiceException.class, () ->
                new ClinicStaffAuthenticationProvider(service).authenticate(
                        new UsernamePasswordAuthenticationToken("assistant", "password")));
    }
}
