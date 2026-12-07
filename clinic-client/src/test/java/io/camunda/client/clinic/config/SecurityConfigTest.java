package io.camunda.client.clinic.config;

import io.camunda.client.clinic.dto.User;
import io.camunda.client.clinic.service.UserService;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.autoconfigure.web.servlet.WebMvcTest;
import org.springframework.boot.test.mock.mockito.MockBean;
import org.springframework.context.annotation.Import;
import org.springframework.http.ResponseEntity;
import org.springframework.test.web.servlet.MockMvc;
import reactor.core.publisher.Mono;

import static org.mockito.ArgumentMatchers.any;
import static org.mockito.Mockito.when;
import static org.springframework.security.test.web.servlet.request.SecurityMockMvcRequestPostProcessors.csrf;
import static org.springframework.security.test.web.servlet.request.SecurityMockMvcRequestPostProcessors.user;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.post;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.redirectedUrl;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

@WebMvcTest(properties = {
        "CLIENT_PORT=0",
        "SERVER_BASE_URL=http://localhost:8081",
        "CLINIC_INTERNAL_TOKEN=test-internal-token",
        "CLINIC_STAFF_USERNAME=clinic",
        "CLINIC_STAFF_PASSWORD=staff-secret"
})
@Import(SecurityConfig.class)
class SecurityConfigTest {

    @Autowired
    private MockMvc mockMvc;

    @MockBean
    private UserService userService;

    @MockBean
    private PatientAuthenticationProvider patientAuthenticationProvider;

    @MockBean
    private ClinicStaffAuthenticationProvider clinicStaffAuthenticationProvider;

    @Test
    void redirectsAnonymousPatientRoutesToPatientLogin() throws Exception {
        mockMvc.perform(get("/dashboard"))
                .andExpect(status().is3xxRedirection())
                .andExpect(redirectedUrl("/login"));
    }

    @Test
    void redirectsAnonymousClinicRoutesToStaffLogin() throws Exception {
        mockMvc.perform(get("/clinic/dashboard"))
                .andExpect(status().is3xxRedirection())
                .andExpect(redirectedUrl("/clinic/login"));
    }

    @Test
    void patientRoleCannotAccessClinicRoutes() throws Exception {
        mockMvc.perform(get("/clinic/dashboard").with(user("patient").roles("PATIENT")))
                .andExpect(status().isForbidden());
    }

    @Test
    void clinicRoleCannotAccessPatientRoutes() throws Exception {
        mockMvc.perform(get("/dashboard").with(user("clinic").roles("CLINIC_STAFF")))
                .andExpect(status().isForbidden());
    }

    @Test
    void ordinaryClinicStaffCannotAccessStaffAdministration() throws Exception {
        mockMvc.perform(get("/clinic/admin/staff").with(user("assistant").roles("CLINIC_STAFF")))
                .andExpect(status().isForbidden());
    }

    @Test
    void rejectsClinicLoginPostWithoutCsrfToken() throws Exception {
        mockMvc.perform(post("/clinic/login")
                        .param("username", "clinic")
                        .param("password", "staff-secret"))
                .andExpect(status().isForbidden());
    }

    @Test
    void rejectsStateChangingRequestWithoutCsrfToken() throws Exception {
        mockMvc.perform(post("/registerUser").param("email", "patient@example.invalid"))
                .andExpect(status().isForbidden());
    }

    @Test
    void acceptsRegistrationPostWithCsrfToken() throws Exception {
        when(userService.registerUser(any(User.class)))
                .thenReturn(Mono.just(ResponseEntity.ok(new User())));
        mockMvc.perform(post("/registerUser")
                        .with(csrf())
                        .param("email", "patient@example.invalid")
                        .param("userName", "Patient")
                        .param("password", "password")
                        .param("phoneNumber", "123456"))
                .andExpect(status().isOk());
    }
}
