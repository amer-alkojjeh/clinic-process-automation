package io.camunda.client.clinic.config;

import io.camunda.client.clinic.dto.User;
import jakarta.servlet.http.HttpSession;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;
import org.springframework.core.annotation.Order;
import org.springframework.security.config.Customizer;
import org.springframework.security.config.annotation.web.builders.HttpSecurity;
import org.springframework.security.config.annotation.web.configuration.EnableWebSecurity;
import org.springframework.security.config.annotation.web.configurers.AbstractHttpConfigurer;
import org.springframework.security.core.Authentication;
import org.springframework.security.core.session.SessionRegistry;
import org.springframework.security.core.session.SessionRegistryImpl;
import org.springframework.security.web.session.HttpSessionEventPublisher;
import org.springframework.security.web.SecurityFilterChain;
import org.springframework.security.web.authentication.AuthenticationFailureHandler;
import org.springframework.security.web.authentication.AuthenticationSuccessHandler;

@Configuration
@EnableWebSecurity
public class SecurityConfig {

    @Bean
    public SessionRegistry sessionRegistry() {
        return new SessionRegistryImpl();
    }

    @Bean
    public HttpSessionEventPublisher httpSessionEventPublisher() {
        return new HttpSessionEventPublisher();
    }

    @Bean
    @Order(1)
    public SecurityFilterChain clinicSecurityFilterChain(
            HttpSecurity http,
            ClinicStaffAuthenticationProvider authenticationProvider,
            SessionRegistry sessionRegistry) throws Exception {

        AuthenticationSuccessHandler successHandler = (request, response, authentication) -> {
            HttpSession session = request.getSession(true);
            session.removeAttribute("user");
            session.removeAttribute("clinicStaffAuthenticated");

            if (authentication.getPrincipal() instanceof ClinicStaffPrincipal staff) {
                session.setAttribute("clinicStaffAuthenticated", Boolean.TRUE);
                session.setAttribute("clinicStaffId", staff.id());
                session.setAttribute("clinicStaffRole", staff.role());
                session.setAttribute("clinicStaffDisplayName", staff.displayName());
                response.sendRedirect("/clinic/dashboard");
                return;
            }
            response.sendError(403);
        };

        AuthenticationFailureHandler failureHandler = (request, response, exception) -> {
            HttpSession session = request.getSession(false);
            if (session != null) {
                session.removeAttribute("clinicStaffAuthenticated");
                session.removeAttribute("clinicStaffId");
                session.removeAttribute("clinicStaffRole");
                session.removeAttribute("clinicStaffDisplayName");
            }
            response.sendRedirect("/clinic/login?error");
        };

        http
                .securityMatcher("/clinic/**")
                .authenticationProvider(authenticationProvider)
                .authorizeHttpRequests(authorize -> authorize
                        .requestMatchers("/clinic/login").permitAll()
                        .requestMatchers("/clinic/admin/**").hasRole("CLINIC_ADMIN")
                        .anyRequest().hasRole("CLINIC_STAFF")
                )
                .exceptionHandling(exception -> exception.authenticationEntryPoint(
                        (request, response, authException) -> response.sendRedirect("/clinic/login")))
                .formLogin(form -> form
                        .loginPage("/clinic/login")
                        .loginProcessingUrl("/clinic/login")
                        .usernameParameter("username")
                        .passwordParameter("password")
                        .successHandler(successHandler)
                        .failureHandler(failureHandler)
                        .permitAll()
                )
                .logout(logout -> logout
                        .logoutUrl("/clinic/logout")
                        .logoutSuccessUrl("/clinic/login?logout")
                        .invalidateHttpSession(true)
                        .clearAuthentication(true)
                        .deleteCookies("JSESSIONID")
                )
                .sessionManagement(session -> session
                        .sessionFixation(fixation -> fixation.changeSessionId())
                        .maximumSessions(-1)
                        .sessionRegistry(sessionRegistry)
                        .expiredUrl("/clinic/login?expired"))
                .csrf(Customizer.withDefaults())
                .httpBasic(AbstractHttpConfigurer::disable);

        return http.build();
    }

    @Bean
    @Order(2)
    public SecurityFilterChain patientSecurityFilterChain(
            HttpSecurity http,
            PatientAuthenticationProvider authenticationProvider) throws Exception {

        AuthenticationSuccessHandler successHandler = (request, response, authentication) -> {
            HttpSession session = request.getSession(true);
            session.removeAttribute("clinicStaffAuthenticated");
            session.removeAttribute("clinicStaffId");
            session.removeAttribute("clinicStaffRole");
            session.removeAttribute("clinicStaffDisplayName");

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
            }
            response.sendRedirect("/login?error");
        };

        http
                .authenticationProvider(authenticationProvider)
                .authorizeHttpRequests(authorize -> authorize
                        .requestMatchers(
                                "/", "/login", "/register", "/registerUser",
                                "/loginUser", "/error"
                        ).permitAll()
                        .requestMatchers(
                                "/css/**", "/js/**", "/fonts/**", "/vendor/**",
                                "/icons/**", "/img01.png", "/favicon.ico"
                        ).permitAll()
                        .requestMatchers(
                                "/dashboard", "/notifications", "/notifications/**",
                                "/treatments/**", "/treatmentSent",
                                "/treatmentStatus", "/feedback", "/submitFeedback",
                                "/feedbackSubmitted", "/sendRequest", "/respondToTreatment",
                                "/logout"
                        ).hasRole("PATIENT")
                        .anyRequest().denyAll()
                )
                .exceptionHandling(exception -> exception.authenticationEntryPoint(
                        (request, response, authException) -> response.sendRedirect("/login")))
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
                        .logoutUrl("/logout")
                        .logoutSuccessUrl("/login?logout")
                        .invalidateHttpSession(true)
                        .clearAuthentication(true)
                        .deleteCookies("JSESSIONID")
                )
                .sessionManagement(session -> session.sessionFixation(fixation -> fixation.changeSessionId()))
                .csrf(Customizer.withDefaults())
                .httpBasic(AbstractHttpConfigurer::disable);

        return http.build();
    }
}
