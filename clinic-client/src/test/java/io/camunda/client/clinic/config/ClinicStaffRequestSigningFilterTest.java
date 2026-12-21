package io.camunda.client.clinic.config;

import org.junit.jupiter.api.Test;
import org.springframework.http.HttpMethod;
import org.springframework.http.HttpStatus;
import org.springframework.web.reactive.function.client.ClientRequest;
import org.springframework.web.reactive.function.client.ClientResponse;
import javax.crypto.Mac;
import javax.crypto.spec.SecretKeySpec;
import java.net.URI;
import java.nio.charset.StandardCharsets;
import java.time.Instant;
import java.util.Base64;
import java.util.concurrent.atomic.AtomicReference;
import static org.junit.jupiter.api.Assertions.*;

class ClinicStaffRequestSigningFilterTest {
    private static final String SECRET = "a-random-32-byte-minimum-test-assertion-secret";
    private final ClinicStaffRequestSigningFilter filter =
            new ClinicStaffRequestSigningFilter(SECRET);

    @Test
    void signsActorAndActualHttpMethodAndPath() throws Exception {
        ClientRequest request = ClientRequest.create(HttpMethod.PATCH,
                URI.create("http://clinic-server:8080/client/clinic/staff/42/enabled"))
                .header("X-Clinic-Staff-Id", "7")
                .build();
        AtomicReference<ClientRequest> forwarded = new AtomicReference<>();
        filter.filter(request, next -> {
            forwarded.set(next);
            return reactor.core.publisher.Mono.just(
                    ClientResponse.create(HttpStatus.OK).build());
        }).block();

        ClientRequest result = forwarded.get();
        assertNotNull(result);
        String stamp = result.headers().getFirst("X-Clinic-Staff-Timestamp");
        String signature = result.headers().getFirst("X-Clinic-Staff-Signature");
        assertNotNull(stamp);
        assertNotNull(signature);
        assertTrue(Math.abs(Instant.now().getEpochSecond() - Long.parseLong(stamp)) <= 3);
        Mac mac = Mac.getInstance("HmacSHA256");
        mac.init(new SecretKeySpec(SECRET.getBytes(StandardCharsets.UTF_8), "HmacSHA256"));
        String canonical = "7\n" + stamp + "\nPATCH\n/client/clinic/staff/42/enabled";
        String expected = Base64.getUrlEncoder().withoutPadding().encodeToString(
                mac.doFinal(canonical.getBytes(StandardCharsets.UTF_8)));
        assertEquals(expected, signature);
    }

    @Test
    void doesNotSignPatientOrStaffLoginRequests() {
        ClientRequest request = ClientRequest.create(HttpMethod.POST,
                URI.create("http://clinic-server:8080/client/clinic/staff/authenticate")).build();
        AtomicReference<ClientRequest> forwarded = new AtomicReference<>();
        filter.filter(request, next -> {
            forwarded.set(next);
            return reactor.core.publisher.Mono.just(
                    ClientResponse.create(HttpStatus.OK).build());
        }).block();
        assertNull(forwarded.get().headers().getFirst("X-Clinic-Staff-Signature"));
    }

    @Test
    void rejectsWeakSecret() {
        assertThrows(IllegalArgumentException.class,
                () -> new ClinicStaffRequestSigningFilter("weak"));
    }
}
