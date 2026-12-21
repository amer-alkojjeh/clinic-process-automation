package io.camunda.client.clinic.config;

import io.camunda.client.clinic.dto.ClinicStaffAccountView;
import io.camunda.client.clinic.service.UserService;
import org.springframework.http.ResponseEntity;
import org.springframework.security.authentication.AuthenticationProvider;
import org.springframework.security.authentication.AuthenticationServiceException;
import org.springframework.security.authentication.BadCredentialsException;
import org.springframework.security.authentication.UsernamePasswordAuthenticationToken;
import org.springframework.security.core.Authentication;
import org.springframework.security.core.AuthenticationException;
import org.springframework.stereotype.Component;
import org.springframework.web.reactive.function.client.WebClientResponseException;

import java.time.Duration;

@Component
public class ClinicStaffAuthenticationProvider implements AuthenticationProvider {

    private final UserService userService;

    public ClinicStaffAuthenticationProvider(UserService userService) {
        this.userService = userService;
    }

    @Override
    public Authentication authenticate(Authentication authentication) throws AuthenticationException {
        String username = authentication.getName();
        Object credentials = authentication.getCredentials();
        String password = credentials == null ? null : credentials.toString();

        if (username == null || username.isBlank() || password == null || password.isBlank()) {
            throw new BadCredentialsException("Invalid username or password");
        }

        try {
            ResponseEntity<ClinicStaffAccountView> response = userService
                    .authenticateClinicStaff(username, password)
                    .block(Duration.ofSeconds(10));

            if (response == null || !response.getStatusCode().is2xxSuccessful()
                    || response.getBody() == null || !response.getBody().enabled()) {
                throw new BadCredentialsException("Invalid username or password");
            }

            ClinicStaffAccountView account = response.getBody();
            ClinicStaffPrincipal principal = new ClinicStaffPrincipal(
                    account.id(), account.username(), account.displayName(), account.role());
            return new UsernamePasswordAuthenticationToken(principal, null, principal.getAuthorities());
        } catch (WebClientResponseException exception) {
            if (exception.getStatusCode().is4xxClientError()) {
                throw new BadCredentialsException("Invalid username or password");
            }
            throw new AuthenticationServiceException("Clinic staff authentication service is unavailable", exception);
        } catch (AuthenticationException exception) {
            throw exception;
        } catch (RuntimeException exception) {
            throw new AuthenticationServiceException("Clinic staff authentication service is unavailable", exception);
        }
    }

    @Override
    public boolean supports(Class<?> authentication) {
        return UsernamePasswordAuthenticationToken.class.isAssignableFrom(authentication);
    }
}
