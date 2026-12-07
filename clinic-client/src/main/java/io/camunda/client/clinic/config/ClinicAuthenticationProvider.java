package io.camunda.client.clinic.config;

import io.camunda.client.clinic.dto.ApiResponse;
import io.camunda.client.clinic.dto.User;
import io.camunda.client.clinic.service.UserService;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.http.ResponseEntity;
import org.springframework.security.authentication.AuthenticationProvider;
import org.springframework.security.authentication.AuthenticationServiceException;
import org.springframework.security.authentication.BadCredentialsException;
import org.springframework.security.authentication.UsernamePasswordAuthenticationToken;
import org.springframework.security.core.Authentication;
import org.springframework.security.core.AuthenticationException;
import org.springframework.security.core.authority.SimpleGrantedAuthority;
import org.springframework.stereotype.Component;
import org.springframework.web.reactive.function.client.WebClientResponseException;

import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.time.Duration;
import java.util.List;

@Component
public class ClinicAuthenticationProvider implements AuthenticationProvider {

    private final UserService userService;
    private final String clinicStaffUsername;
    private final String clinicStaffPassword;

    public ClinicAuthenticationProvider(
            UserService userService,
            @Value("\${clinic.staff.username}") String clinicStaffUsername,
            @Value("\${clinic.staff.password}") String clinicStaffPassword) {
        this.userService = userService;
        this.clinicStaffUsername = clinicStaffUsername;
        this.clinicStaffPassword = clinicStaffPassword;
    }

    @Override
    public Authentication authenticate(Authentication authentication) throws AuthenticationException {
        String username = authentication.getName();
        Object credentials = authentication.getCredentials();
        String password = credentials == null ? null : credentials.toString();

        boolean staffUsernameMatches = constantTimeEquals(clinicStaffUsername, username);
        boolean staffPasswordMatches = constantTimeEquals(clinicStaffPassword, password);
        if (staffUsernameMatches & staffPasswordMatches) {
            return new UsernamePasswordAuthenticationToken(
                    username, null, List.of(new SimpleGrantedAuthority("ROLE_CLINIC_STAFF")));
        }

        if (username == null || username.isBlank() || password == null || password.isBlank()) {
            throw new BadCredentialsException("Invalid username or password");
        }

        try {
            ResponseEntity<ApiResponse<User>> response = userService
                    .loginUser(new User(username, password))
                    .block(Duration.ofSeconds(10));

            if (response == null || !response.getStatusCode().is2xxSuccessful()
                    || response.getBody() == null || response.getBody().getData() == null) {
                throw new BadCredentialsException("Invalid username or password");
            }

            User authenticatedUser = response.getBody().getData();
            PatientPrincipal principal = new PatientPrincipal(
                    authenticatedUser.getId(),
                    authenticatedUser.getEmail(),
                    authenticatedUser.getUserName(),
                    authenticatedUser.getPhoneNumber()
            );
            return new UsernamePasswordAuthenticationToken(principal, null, principal.getAuthorities());
        } catch (WebClientResponseException exception) {
            if (exception.getStatusCode().is4xxClientError()) {
                throw new BadCredentialsException("Invalid username or password");
            }
            throw new AuthenticationServiceException("Patient authentication service is unavailable", exception);
        } catch (AuthenticationException exception) {
            throw exception;
        } catch (RuntimeException exception) {
            throw new AuthenticationServiceException("Patient authentication service is unavailable", exception);
        }
    }

    @Override
    public boolean supports(Class<?> authentication) {
        return UsernamePasswordAuthenticationToken.class.isAssignableFrom(authentication);
    }

    private boolean constantTimeEquals(String expected, String supplied) {
        if (expected == null || supplied == null) {
            return false;
        }
        return MessageDigest.isEqual(
                expected.getBytes(StandardCharsets.UTF_8),
                supplied.getBytes(StandardCharsets.UTF_8)
        );
    }
}
