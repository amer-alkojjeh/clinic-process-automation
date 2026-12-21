package io.camunda.server.clinic.config;

import jakarta.servlet.FilterChain;
import jakarta.servlet.ServletException;
import jakarta.servlet.http.HttpServletRequest;
import jakarta.servlet.http.HttpServletResponse;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.core.Ordered;
import org.springframework.core.annotation.Order;
import org.springframework.stereotype.Component;
import org.springframework.web.filter.OncePerRequestFilter;

import javax.crypto.Mac;
import javax.crypto.spec.SecretKeySpec;
import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.security.GeneralSecurityException;
import java.security.MessageDigest;
import java.time.Instant;
import java.util.Base64;
import java.util.Locale;

@Component
@Order(Ordered.HIGHEST_PRECEDENCE + 1)
public class ClinicStaffAssertionFilter extends OncePerRequestFilter {
    public static final String STAFF_ID_HEADER = "X-Clinic-Staff-Id";
    public static final String TIMESTAMP_HEADER = "X-Clinic-Staff-Timestamp";
    public static final String SIGNATURE_HEADER = "X-Clinic-Staff-Signature";

    private final byte[] key;

    public ClinicStaffAssertionFilter(
            @Value("${clinic.staff.assertion-secret}") String secret) {
        if (secret == null || secret.getBytes(StandardCharsets.UTF_8).length < 32)
            throw new IllegalArgumentException("CLINIC_STAFF_ASSERTION_SECRET must contain at least 32 UTF-8 bytes");
        this.key = secret.getBytes(StandardCharsets.UTF_8);
    }

    @Override
    protected boolean shouldNotFilter(HttpServletRequest request) {
        String path = request.getRequestURI().substring(request.getContextPath().length());
        if (path.equals("/client/clinic/staff/authenticate")) return true;
        if (path.equals("/client/clinic/staff") || path.startsWith("/client/clinic/staff/")) return false;
        if (path.equals("/client/clinic/treatments")
                || path.startsWith("/client/clinic/treatments/")) return false;
        return !path.matches("/client/treatments/[0-9]+/(clinic-review|clinic-decision)");
    }

    @Override
    protected void doFilterInternal(
            HttpServletRequest request, HttpServletResponse response, FilterChain chain)
            throws ServletException, IOException {
        String actorId = request.getHeader(STAFF_ID_HEADER);
        String timestamp = request.getHeader(TIMESTAMP_HEADER);
        String signature = request.getHeader(SIGNATURE_HEADER);
        String path = request.getRequestURI().substring(request.getContextPath().length());

        if (!isValid(actorId, timestamp, signature, request.getMethod(), path)) {
            response.sendError(HttpServletResponse.SC_FORBIDDEN);
            return;
        }

        // The controller will re-fetch the staff row and enforce its current role.
        chain.doFilter(request, response);
    }

    boolean isValid(String actorId, String timestamp, String signature, String method, String path) {
        if (actorId == null || timestamp == null || signature == null
                || !actorId.matches("[1-9][0-9]{0,18}")) return false;
        try {
            if (Long.parseLong(actorId) <= 0) return false;
            long time = Long.parseLong(timestamp);
            long now = Instant.now().getEpochSecond();
            if (time < now - 120 || time > now + 30) return false;

            byte[] supplied = Base64.getUrlDecoder().decode(signature);
            if (supplied.length != 32) return false;
            Mac mac = Mac.getInstance("HmacSHA256");
            mac.init(new SecretKeySpec(key, "HmacSHA256"));
            String payload = actorId + "\n" + timestamp + "\n"
                    + method.toUpperCase(Locale.ROOT) + "\n" + path;
            byte[] expected = mac.doFinal(payload.getBytes(StandardCharsets.UTF_8));
            return MessageDigest.isEqual(expected, supplied);
        } catch (IllegalArgumentException | GeneralSecurityException ex) {
            return false;
        }
    }
}
