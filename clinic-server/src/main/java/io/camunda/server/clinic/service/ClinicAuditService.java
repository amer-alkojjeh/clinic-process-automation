package io.camunda.server.clinic.service;

import io.camunda.server.clinic.dto.ClinicAuditEvent;
import io.camunda.server.clinic.dto.ClinicStaffAccount;
import io.camunda.server.clinic.dto.ClinicStaffRole;
import io.camunda.server.clinic.repository.ClinicAuditEventRepository;
import io.camunda.server.clinic.repository.ClinicStaffRepository;
import org.springframework.http.HttpStatus;
import org.springframework.stereotype.Service;
import org.springframework.web.server.ResponseStatusException;

@Service
public class ClinicAuditService {

    private final ClinicStaffRepository staffRepository;
    private final ClinicAuditEventRepository auditRepository;

    public ClinicAuditService(
            ClinicStaffRepository staffRepository,
            ClinicAuditEventRepository auditRepository) {
        this.staffRepository = staffRepository;
        this.auditRepository = auditRepository;
    }

    /**
     * Resolve the actor against the persisted account instead of trusting role or
     * username information supplied by a caller. The internal API itself is
     * protected by a service-to-service credential.
     */
    public ClinicStaffAccount requireActiveStaff(Long actorId) {
        if (actorId == null) {
            throw new ResponseStatusException(HttpStatus.FORBIDDEN, "Clinic staff identity is required");
        }
        ClinicStaffAccount actor = staffRepository.findById(actorId)
                .orElseThrow(() -> new ResponseStatusException(
                        HttpStatus.FORBIDDEN, "Clinic staff account was not found"));
        if (!actor.isEnabled()) {
            throw new ResponseStatusException(HttpStatus.FORBIDDEN, "Clinic staff account is disabled");
        }
        return actor;
    }

    public ClinicStaffAccount requireAdministrator(Long actorId) {
        ClinicStaffAccount actor = requireActiveStaff(actorId);
        if (actor.getRole() != ClinicStaffRole.CLINIC_ADMIN) {
            throw new ResponseStatusException(HttpStatus.FORBIDDEN, "Clinic administrator access is required");
        }
        return actor;
    }

    /**
     * Call inside the same transaction as the business mutation. A failing audit
     * insert must roll back the mutation instead of leaving an unaudited change.
     * Failed attempts, read access, and cross-service actor attestation are
     * separate hardening tasks.
     */
    public void recordSuccess(
            ClinicStaffAccount actor, String action, String targetType, Long targetId) {
        ClinicAuditEvent event = new ClinicAuditEvent();
        event.setActorStaffId(actor.getId());
        event.setActorUsername(actor.getUsername());
        event.setActorRole(actor.getRole().name());
        event.setAction(action);
        event.setTargetType(targetType);
        event.setTargetId(targetId);
        event.setOutcome("SUCCESS");
        auditRepository.save(event);
    }
}
