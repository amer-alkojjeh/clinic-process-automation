package io.camunda.client.clinic.controller;

import io.camunda.client.clinic.dto.User;
import io.camunda.client.clinic.service.UserService;
import org.junit.jupiter.api.Test;
import org.springframework.mock.web.MockHttpSession;
import org.springframework.http.ResponseEntity;
import java.util.List;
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
    void authenticatedDashboardLoadsPersistentTreatmentHistory() {
        UserService service = mock(UserService.class);
        User user = new User("patient@example.invalid", "test");
        user.setId(42L);
        MockHttpSession session = new MockHttpSession();
        session.setAttribute("user", user);
        when(service.getTreatmentsForUser(42L)).thenReturn(Mono.just(ResponseEntity.ok(List.of())));

        ExtendedModelMap model = new ExtendedModelMap();
        UserController controller = new UserController(service, "clinic", "secret");

        assertEquals("dashboard", controller.dashboard(session, model).block());
        assertEquals(List.of(), model.get("treatments"));
    }

    @Test
    void unauthenticatedTreatmentHistorySelectionRedirectsToLogin() {
        UserController controller = new UserController(mock(UserService.class), "clinic", "secret");
        assertEquals("redirect:/login",
                controller.openTreatment(1L, new MockHttpSession(), new RedirectAttributesModelMap()).block());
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
