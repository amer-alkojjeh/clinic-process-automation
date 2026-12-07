package io.camunda.server.clinic.controller;

import io.camunda.server.clinic.dto.ClinicStaffAccountView;
import io.camunda.server.clinic.dto.ClinicStaffCreateRequest;
import io.camunda.server.clinic.dto.ClinicStaffEnabledRequest;
import io.camunda.server.clinic.dto.ClinicStaffLoginRequest;
import io.camunda.server.clinic.service.ClinicAuditService;
import io.camunda.server.clinic.service.ClinicStaffService;
import io.camunda.server.clinic.dto.ClinicStaffAccount;
import jakarta.transaction.Transactional;
import jakarta.validation.Valid;
import org.springframework.http.HttpStatus;
import org.springframework.http.ResponseEntity;
import org.springframework.web.bind.annotation.*;

import java.util.List;

@RestController
@RequestMapping("/client/clinic/staff")
public class ClinicStaffController {

    private final ClinicStaffService clinicStaffService;
    private final ClinicAuditService auditService;

    public ClinicStaffController(ClinicStaffService clinicStaffService, ClinicAuditService auditService) {
        this.clinicStaffService = clinicStaffService;
        this.auditService = auditService;
    }

    @PostMapping("/authenticate")
    public ResponseEntity<ClinicStaffAccountView> authenticate(
            @Valid @RequestBody ClinicStaffLoginRequest request) {
        return clinicStaffService.authenticate(request.username(), request.password())
                .map(ResponseEntity::ok)
                .orElseGet(() -> ResponseEntity.status(HttpStatus.UNAUTHORIZED).build());
    }

    @GetMapping
    public ResponseEntity<List<ClinicStaffAccountView>> listAccounts(
            @RequestHeader("X-Clinic-Staff-Id") Long actorId) {
        auditService.requireAdministrator(actorId);
        return ResponseEntity.ok(clinicStaffService.listAccounts());
    }

    @Transactional
    @PostMapping
    public ResponseEntity<ClinicStaffAccountView> createStaffAccount(
            @Valid @RequestBody ClinicStaffCreateRequest request,
            @RequestHeader("X-Clinic-Staff-Id") Long actorId) {
        ClinicStaffAccount actor = auditService.requireAdministrator(actorId);
        ClinicStaffAccountView created = clinicStaffService.createStaffAccount(request);
        auditService.recordSuccess(actor, "STAFF_ACCOUNT_CREATED", "CLINIC_STAFF", created.id());
        return ResponseEntity.status(HttpStatus.CREATED).body(created);
    }

    @Transactional
    @PatchMapping("/{id}/enabled")
    public ResponseEntity<ClinicStaffAccountView> setStaffEnabled(
            @PathVariable Long id,
            @Valid @RequestBody ClinicStaffEnabledRequest request,
            @RequestHeader("X-Clinic-Staff-Id") Long actorId) {
        ClinicStaffAccount actor = auditService.requireAdministrator(actorId);
        ClinicStaffAccountView updated = clinicStaffService.setStaffEnabled(id, request.enabled());
        auditService.recordSuccess(actor, request.enabled() ? "STAFF_ACCOUNT_ENABLED"
                : "STAFF_ACCOUNT_DISABLED", "CLINIC_STAFF", updated.id());
        return ResponseEntity.ok(updated);
    }
}
