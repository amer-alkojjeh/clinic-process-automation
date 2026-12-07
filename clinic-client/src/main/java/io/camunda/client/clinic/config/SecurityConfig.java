package io.camunda.client.clinic.config;

import io.camunda.client.clinic.dto.User;
import jakarta.servlet.http.HttpSession;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;
import org.springframework.http.HttpMethod;
import org.springframework.security.config.Customizer;
import org.springframework.security.config.annotation.web.builders.HttpSecurity;
import org.springframework.security.config.annotation.web.configuration.EnableWebSecurity;
import org.springframework.security.config.annotation.web.configurers.AbstractHttpConfigurer;
import org.springframework.security.core.Authentication;
import org.springframework.security.web.SecurityFilterChain;
import org.springframework.security.web.authentication.AuthenticationFailureHandler;
import org.springframework.security.web.authentication.AuthenticationSuccessHandler;
import org.springframework.security.web.util.matcher.AntPathRequestMatcher;
import org.springframework.security.web.util.matcher.OrRequestMatcher;

@Configuration
@EnableWebSecurity
public class SecurityConfig {

    @Bean
    public SecurityFilterChain securityFilterChain(
            HttpSecurity http,
            ClinicAuthenticationProvider authenticationProvider) throws Exception {

        AuthenticationSuccessHandler successHandler = (request, response, authentication) -> {
            HttpSession session = request.getSession(true);
            session.removeAttribute("user");
            session.removeAttribute("clinicStaffAuthenticated");

            if (hasAuthority(authentication, "ROLE_CLINIC_STAFF")) {
                session.setAttribute("clinicStaffAuthenticated", Boolean.TRUE);
                response.sendRedirect("/clinic/dashboard");
                return;
            }

            if (authentication.getPrincipal() instanceof PatientPrincipal patient) {
                User user = new User();
                user.setId(patient.id());
                user.setEmail(patient.email());
                user.setUserName(patient.userName());
                user.setPhoneNumber(patient.phoneNumber());
                session.setAttribute("user", user);
                response.sendRedirect("/dashboard");
                return;
            }

            response.sendError(403);
        };

        AuthenticationFailureHandler failureHandler = (request, response, exception) -> {
            HttpSession session = request.getSession(false);
            if (session != null) {
                session.removeAttribute("user");
                session.removeAttribute("clinicStaffAuthenticated");
            }
            String referer = request.getHeader("Referer");
            response.sendRedirect(referer != null && referer.contains("/clinic/login")
                    ? "/clinic/login?error"
                    : "/login?error");
        };

        http
                .authenticationProvider(authenticationProvider)
                .authorizeHttpRequests(authorize -> authorize
                        .requestMatchers(
                                "/", "/login", "/clinic/login", "/register",
                                "/registerUser", "/loginUser", "/error"
                        ).permitAll()
                        .requestMatchers(
                                "/css/**", "/js/**", "/fonts/**", "/vendor/**",
                                "/icons/**", "/img01.png", "/favicon.ico"
                        ).permitAll()
                        .requestMatchers("/clinic/**").hasRole("CLINIC_STAFF")
                        .requestMatchers(
                                "/dashboard", "/treatments/**", "/treatmentSent",
                                "/treatmentStatus", "/feedback", "/submitFeedback",
                                "/feedbackSubmitted", "/sendRequest", "/respondToTreatment"
                        ).hasRole("PATIENT")
                        .anyRequest().denyAll()
                )
                .exceptionHandling(exception -> exception.authenticationEntryPoint((request, response, authException) ->
                        response.sendRedirect(request.getRequestURI().startsWith("/clinic/")
                                ? "/clinic/login"
                                : "/login")))
                .formLogin(form -> form
                        .loginPage("/login")
                        .loginProcessingUrl("/loginUser")
                        .usernameParameter("username")
                        .passwordParameter("password")
                        .successHandler(successHandler)
                        .failureHandler(failureHandler)
                        .permitAll()
                )
                .logout(logout -> logout
                        .logoutRequestMatcher(new OrRequestMatcher(
                                new AntPathRequestMatcher("/logout", HttpMethod.POST.name()),
                                new AntPathRequestMatcher("/clinic/logout", HttpMethod.POST.name())
                        ))
                        .logoutSuccessHandler((request, response, authentication) ->
                                response.sendRedirect(request.getRequestURI().startsWith("/clinic/")
                                        ? "/clinic/login?logout"
                                        : "/login?logout"))
                        .invalidateHttpSession(true)
                        .clearAuthentication(true)
                        .deleteCookies("JSESSIONID")
                )
                .sessionManagement(session -> session.sessionFixation(fixation -> fixation.changeSessionId()))
                .csrf(Customizer.withDefaults())
                .httpBasic(AbstractHttpConfigurer::disable);

        return http.build();
    }

    private boolean hasAuthority(Authentication authentication, String authority) {
        return authentication.getAuthorities().stream()
                .anyMatch(granted -> authority.equals(granted.getAuthority()));
    }
}
