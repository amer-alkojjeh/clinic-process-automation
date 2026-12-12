package io.camunda.server.clinic.config;

import jakarta.servlet.FilterChain;
import org.junit.jupiter.api.Test;
import org.springframework.mock.web.MockHttpServletRequest;
import org.springframework.mock.web.MockHttpServletResponse;
import javax.crypto.Mac;
import javax.crypto.spec.SecretKeySpec;
import java.nio.charset.StandardCharsets;
import java.time.Instant;
import java.util.Base64;
import static org.junit.jupiter.api.Assertions.*;
import static org.mockito.Mockito.*;

class ClinicStaffAssertionFilterTest {
    private static final String SECRET = "a-random-32-byte-minimum-test-assertion-secret";
    private final ClinicStaffAssertionFilter filter = new ClinicStaffAssertionFilter(SECRET);

    private String sign(String actorId, String stamp, String method, String path) throws Exception {
        Mac mac = Mac.getInstance("HmacSHA256");
        mac.init(new SecretKeySpec(SECRET.getBytes(StandardCharsets.UTF_8), "HmacSHA256"));
        String canonical = String.join("\n", actorId, stamp, method, path);
        return Base64.getUrlEncoder().withoutPadding().encodeToString(
                mac.doFinal(canonical.getBytes(StandardCharsets.UTF_8)));
    }

    private MockHttpServletRequest signed(String method, String path, String id, String stamp)
            throws Exception {
        MockHttpServletRequest request = new MockHttpServletRequest(method, path);
        request.addHeader(ClinicStaffAssertionFilter.STAFF_ID_HEADER, id);
        request.addHeader(ClinicStaffAssertionFilter.TIMESTAMP_HEADER, stamp);
        request.addHeader(ClinicStaffAssertionFilter.SIGNATURE_HEADER, sign(id, stamp, method, path));
        return request;
    }

    private void assertRejected(MockHttpServletRequest request) throws Exception {
        MockHttpServletResponse response = new MockHttpServletResponse();
        FilterChain chain = mock(FilterChain.class);
        filter.doFilter(request, response, chain);
        assertEquals(403, response.getStatus());
        verifyNoInteractions(chain);
    }

    @Test
    void rejectsBareStaffIdAndMissingProof() throws Exception {
        MockHttpServletRequest request =
                new MockHttpServletRequest("GET", "/client/clinic/staff");
        request.addHeader(ClinicStaffAssertionFilter.STAFF_ID_HEADER, "1");
        assertRejected(request);
    }

    @Test
    void acceptsValidRequestBoundProofForStaffAction() throws Exception {
        String timestamp = Long.toString(Instant.now().getEpochSecond());
        MockHttpServletRequest request = signed("POST", "/client/treatments/42/clinic-review",
                "7", timestamp);
        MockHttpServletResponse response = new MockHttpServletResponse();
        FilterChain chain = mock(FilterChain.class);
        filter.doFilter(request, response, chain);
        verify(chain).doFilter(request, response);
    }

    @Test
    void clinicReadEndpointsRejectMissingProofAndAcceptSignedStaff() throws Exception {
        String timestamp = Long.toString(Instant.now().getEpochSecond());
        for (String path : new String[]{"/client/clinic/treatments",
                "/client/clinic/treatments/42"}) {
            MockHttpServletRequest unsigned = new MockHttpServletRequest("GET", path);
            unsigned.addHeader(ClinicStaffAssertionFilter.STAFF_ID_HEADER, "7");
            assertRejected(unsigned);

            MockHttpServletRequest signed = signed("GET", path, "7", timestamp);
            MockHttpServletResponse response = new MockHttpServletResponse();
            FilterChain chain = mock(FilterChain.class);
            filter.doFilter(signed, response, chain);
            verify(chain).doFilter(signed, response);
        }
    }

    @Test
    void rejectsTamperedActorMethodAndPath() throws Exception {
        String stamp = Long.toString(Instant.now().getEpochSecond());
        MockHttpServletRequest actor = signed("GET", "/client/clinic/staff", "1", stamp);
        actor.removeHeader(ClinicStaffAssertionFilter.STAFF_ID_HEADER);
        actor.addHeader(ClinicStaffAssertionFilter.STAFF_ID_HEADER, "2");
        assertRejected(actor);
        MockHttpServletRequest method = signed("POST", "/client/clinic/staff", "1", stamp);
        method.setMethod("GET");
        assertRejected(method);
        MockHttpServletRequest path = signed("POST", "/client/treatments/42/clinic-review", "1", stamp);
        path.setRequestURI("/client/treatments/43/clinic-review");
        assertRejected(path);
    }

    @Test
    void rejectsExpiredFutureAndInvalidSignature() throws Exception {
        String path = "/client/clinic/staff";
        long now = Instant.now().getEpochSecond();
        assertRejected(signed("GET", path, "1", Long.toString(now - 121)));
        assertRejected(signed("GET", path, "1", Long.toString(now + 31)));
        MockHttpServletRequest malformed = signed("GET", path, "1", Long.toString(now));
        malformed.removeHeader(ClinicStaffAssertionFilter.SIGNATURE_HEADER);
        malformed.addHeader(ClinicStaffAssertionFilter.SIGNATURE_HEADER, "bad!");
        assertRejected(malformed);
    }

    @Test
    void doesNotAffectStaffAuthenticationAndPatientRoutes() throws Exception {
        for (String path : new String[]{"/client/clinic/staff/authenticate",
                "/client/treatments/42/feedback"}) {
            MockHttpServletRequest request = new MockHttpServletRequest("POST", path);
            MockHttpServletResponse response = new MockHttpServletResponse();
            FilterChain chain = mock(FilterChain.class);
            filter.doFilter(request, response, chain);
            verify(chain).doFilter(request, response);
        }
    }

    @Test
    void rejectsWeakSharedSecrets() {
        assertThrows(IllegalArgumentException.class,
                () -> new ClinicStaffAssertionFilter("weak"));
    }
}
