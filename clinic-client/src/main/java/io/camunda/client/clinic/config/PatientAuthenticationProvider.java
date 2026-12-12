package io.camunda.client.clinic.config;

import io.camunda.client.clinic.dto.ApiResponse;
import io.camunda.client.clinic.dto.User;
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
public class PatientAuthenticationProvider implements AuthenticationProvider {

    private final UserService userService;

    public PatientAuthenticationProvider(UserService userService) {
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
}
