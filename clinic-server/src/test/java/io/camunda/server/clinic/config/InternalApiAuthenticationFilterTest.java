package io.camunda.server.clinic.config;

import jakarta.servlet.FilterChain;
import org.junit.jupiter.api.Test;
import org.springframework.mock.web.MockHttpServletRequest;
import org.springframework.mock.web.MockHttpServletResponse;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertThrows;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.verifyNoInteractions;

class InternalApiAuthenticationFilterTest {

    private final InternalApiAuthenticationFilter filter =
            new InternalApiAuthenticationFilter("test-internal-service-token");

    @Test
    void rejectsMissingInternalTokenForClientApi() throws Exception {
        MockHttpServletRequest request = new MockHttpServletRequest("GET", "/client/clinic/treatments");
        MockHttpServletResponse response = new MockHttpServletResponse();
        FilterChain chain = mock(FilterChain.class);

        filter.doFilter(request, response, chain);

        assertEquals(401, response.getStatus());
        verifyNoInteractions(chain);
    }

    @Test
    void rejectsIncorrectInternalTokenForClientApi() throws Exception {
        MockHttpServletRequest request = new MockHttpServletRequest("POST", "/client/request-treatment");
        request.addHeader(InternalApiAuthenticationFilter.HEADER_NAME, "invalid-token");
        MockHttpServletResponse response = new MockHttpServletResponse();
        FilterChain chain = mock(FilterChain.class);

        filter.doFilter(request, response, chain);

        assertEquals(401, response.getStatus());
        verifyNoInteractions(chain);
    }

    @Test
    void acceptsCorrectInternalTokenForClientApi() throws Exception {
        MockHttpServletRequest request = new MockHttpServletRequest("GET", "/client/clinic/treatments");
        request.addHeader(InternalApiAuthenticationFilter.HEADER_NAME, "test-internal-service-token");
        MockHttpServletResponse response = new MockHttpServletResponse();
        FilterChain chain = mock(FilterChain.class);

        filter.doFilter(request, response, chain);

        verify(chain).doFilter(request, response);
    }

    @Test
    void leavesNonClientRoutesToTheirOwnAuthentication() throws Exception {
        MockHttpServletRequest request = new MockHttpServletRequest("GET", "/engine-rest/process-definition");
        MockHttpServletResponse response = new MockHttpServletResponse();
        FilterChain chain = mock(FilterChain.class);

        filter.doFilter(request, response, chain);

        verify(chain).doFilter(request, response);
    }

    @Test
    void refusesBlankConfiguration() {
        assertThrows(IllegalArgumentException.class, () -> new InternalApiAuthenticationFilter(" "));
    }
}
