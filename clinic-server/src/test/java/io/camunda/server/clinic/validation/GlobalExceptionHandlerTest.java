package io.camunda.server.clinic.validation;

import org.junit.jupiter.api.Test;
import org.springframework.core.MethodParameter;
import org.springframework.http.HttpStatus;
import org.springframework.web.bind.MissingRequestHeaderException;
import org.springframework.web.server.ResponseStatusException;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.mockito.Mockito.mock;

class GlobalExceptionHandlerTest {
    private final GlobalExceptionHandler handler = new GlobalExceptionHandler();

    @Test
    void missingStaffIdentityHeaderReturnsBadRequest() {
        var response = handler.handleMissingHeader(new MissingRequestHeaderException(
                "X-Clinic-Staff-Id", mock(MethodParameter.class)));
        assertEquals(HttpStatus.BAD_REQUEST, response.getStatusCode());
        assertEquals("X-Clinic-Staff-Id", response.getBody().getDetails());
    }

    @Test
    void forbiddenStaffActionRetainsForbiddenStatus() {
        var response = handler.handleResponseStatus(new ResponseStatusException(
                HttpStatus.FORBIDDEN, "Clinic administrator access is required"));
        assertEquals(HttpStatus.FORBIDDEN, response.getStatusCode());
        assertEquals("Request rejected", response.getBody().getError());
    }
}
