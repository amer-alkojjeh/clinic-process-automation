package io.camunda.client.clinic.controller;

import io.camunda.client.clinic.dto.User;
import io.camunda.client.clinic.service.UserService;
import org.junit.jupiter.api.Test;
import org.springframework.mock.web.MockHttpSession;
import org.springframework.ui.ExtendedModelMap;
import org.springframework.web.servlet.mvc.support.RedirectAttributesModelMap;
import reactor.core.publisher.Mono;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.when;

class UserControllerRedirectTest {

    @Test
    void unauthenticatedDashboardRedirectsToDefinedLoginPage() {
        UserController controller = new UserController(mock(UserService.class), "clinic", "secret");
        assertEquals("redirect:/login", controller.dashboard(new MockHttpSession(), new ExtendedModelMap()).block());
    }

    @Test
    void unauthenticatedTreatmentRequestRedirectsToDefinedLoginPage() {
        UserController controller = new UserController(mock(UserService.class), "clinic", "secret");
        assertEquals("redirect:/login", controller.requestSent(
            "Routine Check Up", "2027-01-01", "09:00", "",
            new ExtendedModelMap(), new RedirectAttributesModelMap(), new MockHttpSession()
        ).block());
    }

    @Test
    void unauthenticatedClinicDashboardRedirectsToStaffLogin() {
        UserController controller = new UserController(mock(UserService.class), "clinic", "secret");
        assertEquals("redirect:/clinic/login",
                controller.clinicDashboard(new MockHttpSession(), new ExtendedModelMap()).block());
    }

    @Test
    void unavailableLoginServiceRedirectsToDefinedLoginPage() {
        UserService service = mock(UserService.class);
        when(service.loginUser(any(User.class))).thenReturn(Mono.error(new IllegalStateException("Backend unavailable")));
        UserController controller = new UserController(service, "clinic", "secret");
        assertEquals("redirect:/login", controller.loginUser(
            "test@example.invalid", "test", new ExtendedModelMap(), new MockHttpSession()
        ).block());
    }
}
