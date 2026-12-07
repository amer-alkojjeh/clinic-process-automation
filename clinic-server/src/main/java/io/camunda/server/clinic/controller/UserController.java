package io.camunda.server.clinic.controller;

import io.camunda.server.clinic.dto.*;
import io.camunda.server.clinic.repository.UserRepository;
import io.camunda.server.clinic.service.ProcessService;
import io.camunda.server.clinic.validation.ResourceNotFoundException;
import jakarta.transaction.Transactional;
import org.camunda.bpm.engine.task.Task;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.http.HttpStatus;
import org.springframework.http.ResponseEntity;
import org.springframework.web.bind.annotation.*;

@RestController
@RequestMapping("/client")
public class UserController {

    @Autowired
    private ProcessService processService;

    @Autowired
    private UserRepository userRepository;

    @Transactional
    @PostMapping("/register")
    public ResponseEntity<User> registerUser(@RequestBody User user) {
        boolean existingUser = userRepository.findByEmail(user.getEmail()).isPresent();
        if (existingUser) {
            throw new IllegalArgumentException("User with this email already exists.");
        }
        User savedUser = userRepository.save(user);
        return ResponseEntity.ok(savedUser);
    }

    @PostMapping("/authenticate")
    public boolean authenticateUser(@RequestBody User user) {
        User foundUser = userRepository.findByEmail(user.getEmail())
                .orElseThrow(() -> new ResourceNotFoundException("User with email " + user.getEmail() + " not found"));
        return user.getPassword().equals(foundUser.getPassword());
    }

    @PostMapping("/start")
    public ResponseEntity<User> startProcessManually(@RequestBody User user) {
        processService.startUserProcess(user);
        return ResponseEntity.ok(user);
    }

    @PostMapping("/login")
    public ResponseEntity<ApiResponse<User>> loginUser(@RequestBody User user) {
        User foundUser = userRepository.findByEmail(user.getEmail())
                .orElseThrow(() -> new ResourceNotFoundException("User not found"));

        if (!user.getPassword().equals(foundUser.getPassword())) {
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

    @GetMapping("/treatments/{treatmentId}")
    public ResponseEntity<Treatment> getTreatment(@PathVariable Long treatmentId) {
        return ResponseEntity.ok(processService.getTreatment(treatmentId));
    }

    @Transactional
    @PostMapping("/treatments/{treatmentId}/clinic-review")
    public ResponseEntity<Treatment> reviewClinicRequest(
            @PathVariable Long treatmentId, @RequestBody ClinicReviewRequest request) {
        return ResponseEntity.ok(processService.reviewClinicRequest(treatmentId, request.approved()));
    }

    @Transactional
    @PostMapping("/treatments/{treatmentId}/clinic-decision")
    public ResponseEntity<Treatment> completeClinicDecision(
            @PathVariable Long treatmentId, @RequestBody ClinicDecisionRequest request) {
        return ResponseEntity.ok(processService.completeClinicDecision(
                treatmentId, request.proposedDate(), request.proposedTime(), request.comments()));
    }

    @Transactional
    @PostMapping("/treatments/{treatmentId}/patient-response")
    public ResponseEntity<Treatment> respondToClinicDecision(
            @PathVariable Long treatmentId, @RequestBody PatientResponseRequest request) {
        return ResponseEntity.ok(processService.respondToClinicDecision(treatmentId, request.accepted()));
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
