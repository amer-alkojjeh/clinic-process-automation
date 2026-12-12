package io.camunda.client.clinic.config;

import org.springframework.beans.factory.annotation.Value;
import org.springframework.stereotype.Component;
import org.springframework.web.reactive.function.client.ClientRequest;
import org.springframework.web.reactive.function.client.ClientResponse;
import org.springframework.web.reactive.function.client.ExchangeFilterFunction;
import org.springframework.web.reactive.function.client.ExchangeFunction;
import reactor.core.publisher.Mono;

import javax.crypto.Mac;
import javax.crypto.spec.SecretKeySpec;
import java.nio.charset.StandardCharsets;
import java.security.GeneralSecurityException;
import java.time.Instant;
import java.util.Base64;
import java.util.Locale;

/**
 * Attests the actor identity derived from an authenticated clinic session.
 * The internal API token alone does not permit staff ID impersonation.
 */
@Component
public class ClinicStaffRequestSigningFilter implements ExchangeFilterFunction {
    private final byte[] key;

    public ClinicStaffRequestSigningFilter(
            @Value("${clinic.staff.assertion-secret}") String secret) {
        if (secret == null || secret.getBytes(StandardCharsets.UTF_8).length < 32)
            throw new IllegalArgumentException("CLINIC_STAFF_ASSERTION_SECRET must contain at least 32 UTF-8 bytes");
        this.key = secret.getBytes(StandardCharsets.UTF_8);
    }

    @Override
    public Mono<ClientResponse> filter(ClientRequest request, ExchangeFunction next) {
        String actorId = request.headers().getFirst("X-Clinic-Staff-Id");
        if (actorId == null) return next.exchange(request);

        String timestamp = Long.toString(Instant.now().getEpochSecond());
        String method = request.method().name().toUpperCase(Locale.ROOT);
        String path = request.url().getRawPath();
        String signature = sign(actorId, timestamp, method, path);

        ClientRequest signed = ClientRequest.from(request)
                .headers(headers -> {
                    headers.set("X-Clinic-Staff-Timestamp", timestamp);
                    headers.set("X-Clinic-Staff-Signature", signature);
                }).build();
        return next.exchange(signed);
    }

    String sign(String actorId, String timestamp, String method, String path) {
        try {
            Mac mac = Mac.getInstance("HmacSHA256");
            mac.init(new SecretKeySpec(key, "HmacSHA256"));
            String payload = actorId + "\n" + timestamp + "\n"
                    + method.toUpperCase(Locale.ROOT) + "\n" + path;
            return Base64.getUrlEncoder().withoutPadding().encodeToString(
                    mac.doFinal(payload.getBytes(StandardCharsets.UTF_8)));
        } catch (GeneralSecurityException ex) {
            throw new IllegalStateException("Clinic staff signing is unavailable", ex);
        }
    }
}
