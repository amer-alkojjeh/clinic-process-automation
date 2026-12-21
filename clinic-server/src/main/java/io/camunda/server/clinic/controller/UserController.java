package io.camunda.server.clinic.controller;

import io.camunda.server.clinic.dto.*;
import io.camunda.server.clinic.repository.UserRepository;
import io.camunda.server.clinic.service.PasswordService;
import io.camunda.server.clinic.service.ClinicAuditService;
import io.camunda.server.clinic.dto.ClinicStaffAccount;
import io.camunda.server.clinic.service.ProcessService;
import io.camunda.server.clinic.service.ClinicInvoiceService;
import io.camunda.server.clinic.service.PatientNotificationService;
import io.camunda.server.clinic.validation.ResourceNotFoundException;
import jakarta.transaction.Transactional;
import org.camunda.bpm.engine.task.Task;
import org.springframework.http.HttpStatus;
import org.springframework.http.ResponseEntity;
import org.springframework.web.bind.annotation.*;
import jakarta.validation.Valid;

import java.util.List;

@RestController
@RequestMapping("/client")
public class UserController {

    private final ProcessService processService;
    private final UserRepository userRepository;
    private final PasswordService passwordService;
    private final ClinicAuditService auditService;
    private final ClinicInvoiceService invoiceService;
    private final PatientNotificationService notificationService;

    public UserController(ProcessService processService, UserRepository userRepository,
                          PasswordService passwordService, ClinicAuditService auditService,
                          ClinicInvoiceService invoiceService,
                          PatientNotificationService notificationService) {
        this.processService = processService;
        this.userRepository = userRepository;
        this.passwordService = passwordService;
        this.auditService = auditService;
        this.invoiceService = invoiceService;
        this.notificationService = notificationService;
    }

    @Transactional
    @PostMapping("/register")
    public ResponseEntity<User> registerUser(@Valid @RequestBody User user) {
        user.setPassword(passwordService.encode(user.getPassword()));
        boolean existingUser = userRepository.findByEmail(user.getEmail()).isPresent();
        if (existingUser) {
            throw new IllegalArgumentException("User with this email already exists.");
        }
        User savedUser = userRepository.save(user);
        return ResponseEntity.ok(savedUser);
    }

    @Transactional
    @PostMapping("/authenticate")
    public boolean authenticateUser(@Valid @RequestBody User user) {
        User foundUser = userRepository.findByEmail(user.getEmail())
                .orElseThrow(() -> new ResourceNotFoundException("User with email " + user.getEmail() + " not found"));
        return passwordService.matchesAndUpgrade(foundUser, user.getPassword());
    }

    @PostMapping("/start")
    public ResponseEntity<User> startProcessManually(@RequestBody User user) {
        processService.startUserProcess(user);
        return ResponseEntity.ok(user);
    }

    @Transactional
    @PostMapping("/login")
    public ResponseEntity<ApiResponse<User>> loginUser(@Valid @RequestBody User user) {
        User foundUser = userRepository.findByEmail(user.getEmail())
                .orElseThrow(() -> new ResourceNotFoundException("User not found"));

        if (!passwordService.matchesAndUpgrade(foundUser, user.getPassword())) {
            return ResponseEntity.status(HttpStatus.UNAUTHORIZED)
                    .body(new ApiResponse<>("Invalid password", null));
        }

        var instance = processService.getUserProcessInstance(foundUser);
        return ResponseEntity.ok(new ApiResponse<>("login succeed", instance.getProcessInstanceId(), foundUser));
    }

    @Transactional
    @PostMapping("/request-treatment")
    public ResponseEntity<ApiResponse<Treatment>> sendTreatmentRequest(@RequestBody Treatment treatment) {
        if (treatment.getUserId() == null) {
            throw new IllegalArgumentException("A userId is required for a treatment request");
        }
        User user = userRepository.findById(treatment.getUserId())
                .orElseThrow(() -> new ResourceNotFoundException("User " + treatment.getUserId() + " not found"));

        treatment.setStatus(Treatment.AppointmentStatus.ACTIVE);
        Treatment saved = processService.startTreatmentWorkflow(treatment, user);
        return ResponseEntity.ok(new ApiResponse<>("Treatment request submitted", saved.getProcessInstanceId(), saved));
    }

    @GetMapping("/clinic/treatments")
    public ResponseEntity<List<ClinicTreatmentView>> getClinicQueue(
            @RequestHeader("X-Clinic-Staff-Id") Long actorId) {
        auditService.requireActiveStaff(actorId);
        return ResponseEntity.ok(processService.getClinicQueue());
    }

    @GetMapping("/clinic/treatments/{treatmentId}")
    public ResponseEntity<ClinicTreatmentView> getClinicTreatment(
            @PathVariable Long treatmentId,
            @RequestHeader("X-Clinic-Staff-Id") Long actorId) {
        auditService.requireActiveStaff(actorId);
        return ResponseEntity.ok(processService.getClinicTreatmentView(treatmentId));
    }

    @GetMapping("/treatments")
    public ResponseEntity<List<Treatment>> getTreatmentsForUser(@RequestParam Long userId) {
        return ResponseEntity.ok(processService.getTreatmentsForUser(userId));
    }

    @GetMapping("/treatments/{treatmentId}")
    public ResponseEntity<Treatment> getTreatment(@PathVariable Long treatmentId, @RequestParam Long userId) {
        return ResponseEntity.ok(processService.getTreatmentForUser(treatmentId, userId));
    }

    @GetMapping("/treatments/{treatmentId}/invoice")
    public ResponseEntity<ClinicInvoiceView> getPatientInvoice(
            @PathVariable Long treatmentId, @RequestParam Long userId) {
        return invoiceService.findForPatient(treatmentId, userId)
                .map(ClinicInvoiceView::from)
                .map(ResponseEntity::ok)
                .orElseGet(() -> ResponseEntity.notFound().build());
    }

    @GetMapping("/notifications")
    public ResponseEntity<List<PatientNotificationView>> getNotifications(@RequestParam Long userId) {
        return ResponseEntity.ok(notificationService.getForPatient(userId));
    }

    @Transactional
    @PostMapping("/notifications/{notificationId}/read")
    public ResponseEntity<Void> markNotificationRead(
            @PathVariable Long notificationId, @RequestParam Long userId) {
        notificationService.markRead(notificationId, userId);
        return ResponseEntity.noContent().build();
    }

    @GetMapping("/treatments/{treatmentId}/feedback-availability")
    public ResponseEntity<Boolean> isFeedbackAvailable(
            @PathVariable Long treatmentId, @RequestParam Long userId) {
        return ResponseEntity.ok(processService.isFeedbackAvailable(treatmentId, userId));
    }

    @Transactional
    @PostMapping("/treatments/{treatmentId}/feedback")
    public ResponseEntity<Void> submitFeedback(
            @PathVariable Long treatmentId, @Valid @RequestBody FeedbackRequest request) {
        processService.submitFeedback(treatmentId, request.userId(), request.rating(), request.comments());
        return ResponseEntity.noContent().build();
    }

    @Transactional
    @PostMapping("/treatments/{treatmentId}/clinic-review")
    public ResponseEntity<Treatment> reviewClinicRequest(
            @PathVariable Long treatmentId, @RequestBody ClinicReviewRequest request,
            @RequestHeader("X-Clinic-Staff-Id") Long actorId) {
        ClinicStaffAccount actor = auditService.requireActiveStaff(actorId);
        Treatment result = processService.reviewClinicRequest(treatmentId, request.approved());
        auditService.recordSuccess(actor, "CLINIC_REQUEST_REVIEWED", "TREATMENT", treatmentId);
        return ResponseEntity.ok(result);
    }

    @Transactional
    @PostMapping("/treatments/{treatmentId}/clinic-decision")
    public ResponseEntity<Treatment> completeClinicDecision(
            @PathVariable Long treatmentId, @RequestBody ClinicDecisionRequest request,
            @RequestHeader("X-Clinic-Staff-Id") Long actorId) {
        ClinicStaffAccount actor = auditService.requireActiveStaff(actorId);
        Treatment result = processService.completeClinicDecision(
                treatmentId, request.proposedDate(), request.proposedTime(), request.comments());
        auditService.recordSuccess(actor, result.isClinicConfirmed()
                ? "CLINIC_APPOINTMENT_CONFIRMED" : "CLINIC_ALTERNATIVE_PROPOSED",
                "TREATMENT", treatmentId);
        return ResponseEntity.ok(result);
    }

    @Transactional
    @PostMapping("/treatments/{treatmentId}/patient-response")
    public ResponseEntity<Treatment> respondToClinicDecision(
            @PathVariable Long treatmentId, @Valid @RequestBody PatientResponseRequest request) {
        return ResponseEntity.ok(processService.respondToClinicDecision(
                treatmentId, request.userId(), request.accepted()));
    }

    @GetMapping("/task")
    public ResponseEntity<ApiResponse<ProcessTask>> getTask(@RequestParam String processInstanceId) {
        Task task = processService.getTaskByProcessInstanceId(processInstanceId);
        if (task == null) {
            return ResponseEntity.status(HttpStatus.NOT_FOUND)
                    .body(new ApiResponse<>("Task not found", null));
        }
        ProcessTask dto = TaskMapper.from(task);
        return ResponseEntity.ok(new ApiResponse<>("Task found", task.getProcessInstanceId(), dto));
    }
}
