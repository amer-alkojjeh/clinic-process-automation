package io.camunda.server.clinic.controller;

import io.camunda.server.clinic.dto.ClinicStaffAccountView;
import io.camunda.server.clinic.dto.ClinicStaffCreateRequest;
import io.camunda.server.clinic.dto.ClinicStaffEnabledRequest;
import io.camunda.server.clinic.dto.ClinicStaffLoginRequest;
import io.camunda.server.clinic.service.ClinicStaffService;
import jakarta.validation.Valid;
import org.springframework.http.HttpStatus;
import org.springframework.http.ResponseEntity;
import org.springframework.web.bind.annotation.*;

import java.util.List;

@RestController
@RequestMapping("/client/clinic/staff")
public class ClinicStaffController {

    private final ClinicStaffService clinicStaffService;

    public ClinicStaffController(ClinicStaffService clinicStaffService) {
        this.clinicStaffService = clinicStaffService;
    }

    @PostMapping("/authenticate")
    public ResponseEntity<ClinicStaffAccountView> authenticate(
            @Valid @RequestBody ClinicStaffLoginRequest request) {
        return clinicStaffService.authenticate(request.username(), request.password())
                .map(ResponseEntity::ok)
                .orElseGet(() -> ResponseEntity.status(HttpStatus.UNAUTHORIZED).build());
    }

    @GetMapping
    public ResponseEntity<List<ClinicStaffAccountView>> listAccounts() {
        return ResponseEntity.ok(clinicStaffService.listAccounts());
    }

    @PostMapping
    public ResponseEntity<ClinicStaffAccountView> createStaffAccount(
            @Valid @RequestBody ClinicStaffCreateRequest request) {
        return ResponseEntity.status(HttpStatus.CREATED)
                .body(clinicStaffService.createStaffAccount(request));
    }

    @PatchMapping("/{id}/enabled")
    public ResponseEntity<ClinicStaffAccountView> setStaffEnabled(
            @PathVariable Long id,
            @Valid @RequestBody ClinicStaffEnabledRequest request) {
        return ResponseEntity.ok(clinicStaffService.setStaffEnabled(id, request.enabled()));
    }
}
