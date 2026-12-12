package io.camunda.server.clinic.service;

import io.camunda.server.clinic.dto.ClinicTreatmentView;
import io.camunda.server.clinic.dto.Feedback;
import io.camunda.server.clinic.dto.Treatment;
import io.camunda.server.clinic.dto.User;
import io.camunda.server.clinic.repository.FeedbackRepository;
import io.camunda.server.clinic.repository.TreatmentRepository;
import io.camunda.server.clinic.repository.UserRepository;
import io.camunda.server.clinic.validation.ResourceNotFoundException;
import io.camunda.server.clinic.validation.WorkflowConflictException;
import org.camunda.bpm.engine.RuntimeService;
import org.camunda.bpm.engine.TaskService;
import org.camunda.bpm.engine.runtime.ProcessInstance;
import org.camunda.bpm.engine.task.Task;
import org.springframework.stereotype.Service;

import java.sql.Time;
import java.time.Duration;
import java.time.LocalDate;
import java.time.LocalDateTime;
import java.time.LocalTime;
import java.time.ZoneId;
import java.time.ZonedDateTime;
import java.util.Date;
import java.util.HashMap;
import java.util.List;
import java.util.Map;
import java.util.Objects;

@Service
public class ProcessService {

    private static final String PATIENT_REQUEST_TASK = "treatment_request";
    private static final String CLINIC_REVIEW_TASK = "Task_0ted7la";
    private static final String CLINIC_CONFIRMATION_TASK = "Task_0lz8l9v";
    private static final String CLINIC_ALTERATION_TASK = "Task_161mlly";
    private static final String PATIENT_ALTERATION_RESPONSE_TASK = "Task_PatientAlterationResponse";
    private static final String PATIENT_FEEDBACK_TASK = "Task_12r8s1p";

    private final RuntimeService runtimeService;
    private final TaskService taskService;
    private final UserRepository userRepository;
    private final TreatmentRepository treatmentRepository;
    private final FeedbackRepository feedbackRepository;

    public ProcessService(RuntimeService runtimeService, TaskService taskService,
                          UserRepository userRepository, TreatmentRepository treatmentRepository,
                          FeedbackRepository feedbackRepository) {
        this.runtimeService = runtimeService;
        this.taskService = taskService;
        this.userRepository = userRepository;
        this.treatmentRepository = treatmentRepository;
        this.feedbackRepository = feedbackRepository;
    }

    public ProcessInstance startUserProcess(User user) {
        User foundUser = userRepository.findByEmail(user.getEmail())
                .orElseThrow(() -> new ResourceNotFoundException("User with email " + user.getEmail() + " not found"));
        return runtimeService.startProcessInstanceByKey("user_process", Map.of("userId", foundUser.getId()));
    }

    public ProcessInstance getUserProcessInstance(User user) {
        ProcessInstance instance = runtimeService.createProcessInstanceQuery()
                .processDefinitionKey("user_process")
                .variableValueEquals("userId", user.getId())
                .singleResult();
        return instance != null ? instance : startUserProcess(user);
    }

    public Treatment startTreatmentWorkflow(Treatment treatment, User user) {
        ProcessInstance patientProcess = getUserProcessInstance(user);
        Task requestTask = requireActiveTask(patientProcess.getId(), PATIENT_REQUEST_TASK);

        String requestedDate = formatDate(treatment.getDate());
        String requestedTime = requireTime(treatment.getTime()).toString();
        String duration = calculateAppointmentDuration(treatment.getDate(), treatment.getTime());

        treatment.setStatus(Treatment.AppointmentStatus.ACTIVE);
        treatment = treatmentRepository.save(treatment);

        Map<String, Object> variables = new HashMap<>();
        variables.put("userId", user.getId());
        variables.put("treatmentId", treatment.getId());
        variables.put("requestedDate", requestedDate);
        variables.put("requestedTime", requestedTime);
        variables.put("treatmentType", treatment.getType());
        variables.put("notes", treatment.getNotes());
        variables.put("duration", duration);
        variables.put("accept", false);
        variables.put("done", false);
        taskService.complete(requestTask.getId(), variables);

        Map<String, Object> clinicVariables = new HashMap<>(variables);
        clinicVariables.put("patientProcessInstanceId", patientProcess.getId());
        ProcessInstance clinicProcess = runtimeService.startProcessInstanceByMessage(
                "ClinicTreatmentRequest", String.valueOf(treatment.getId()), clinicVariables);

        runtimeService.setVariable(patientProcess.getId(), "clinicProcessInstanceId", clinicProcess.getId());
        treatment.setPatientProcessInstanceId(patientProcess.getId());
        treatment.setProcessInstanceId(clinicProcess.getId());
        return treatmentRepository.save(treatment);
    }

    public Treatment reviewClinicRequest(Long treatmentId, boolean approved) {
        Treatment treatment = getTreatment(treatmentId);
        if (treatment.getStatus() != Treatment.AppointmentStatus.ACTIVE) {
            throw new WorkflowConflictException("Treatment is not awaiting clinic review");
        }

        Task task = requireActiveTask(treatment.getProcessInstanceId(), CLINIC_REVIEW_TASK);
        taskService.complete(task.getId(), Map.of("ok", approved));
        treatment.setStatus(Treatment.AppointmentStatus.AWAITING_CLINIC_DECISION);
        return treatmentRepository.save(treatment);
    }

    public Treatment completeClinicDecision(Long treatmentId, String proposedDate, String proposedTime, String comments) {
        Treatment treatment = getTreatment(treatmentId);
        if (treatment.getStatus() != Treatment.AppointmentStatus.AWAITING_CLINIC_DECISION) {
            throw new WorkflowConflictException("Treatment is not awaiting a clinic decision");
        }

        Task confirmationTask = findTask(treatment.getProcessInstanceId(), CLINIC_CONFIRMATION_TASK);
        Task alterationTask = findTask(treatment.getProcessInstanceId(), CLINIC_ALTERATION_TASK);
        if ((confirmationTask == null) == (alterationTask == null)) {
            throw new WorkflowConflictException("Expected exactly one active clinic decision task");
        }

        boolean confirmed = confirmationTask != null;
        Task task = confirmed ? confirmationTask : alterationTask;
        String decisionDate;
        String decisionTime;

        if (confirmed) {
            decisionDate = formatDate(treatment.getDate());
            decisionTime = requireTime(treatment.getTime()).toString();
            calculateAppointmentDuration(treatment.getDate(), treatment.getTime());
            treatment.setProposedDate(null);
            treatment.setProposedTime(null);
        } else {
            if (proposedDate == null || proposedDate.isBlank()
                    || proposedTime == null || proposedTime.isBlank()) {
                throw new IllegalArgumentException("A proposed date and time are required for an alteration");
            }
            LocalDate parsedDate = LocalDate.parse(proposedDate);
            LocalTime parsedTime = LocalTime.parse(proposedTime);
            Time sqlTime = Time.valueOf(parsedTime);
            Date sqlDate = java.sql.Date.valueOf(parsedDate);
            calculateAppointmentDuration(sqlDate, sqlTime);
            treatment.setProposedDate(sqlDate);
            treatment.setProposedTime(sqlTime);
            decisionDate = parsedDate.toString();
            decisionTime = parsedTime.toString();
        }

        treatment.setClinicConfirmed(confirmed);
        treatment.setClinicComments(comments);
        treatment.setStatus(Treatment.AppointmentStatus.AWAITING_PATIENT_RESPONSE);
        treatmentRepository.save(treatment);

        Map<String, Object> variables = new HashMap<>();
        variables.put("confirmation", confirmed);
        variables.put("proposedDate", decisionDate);
        variables.put("proposedTime", decisionTime);
        variables.put("clinicComments", comments);
        taskService.complete(task.getId(), variables);
        return treatment;
    }

    public Treatment respondToClinicDecision(Long treatmentId, Long userId, boolean accepted) {
        Treatment treatment = getTreatmentForUser(treatmentId, userId);
        if (treatment.getStatus() != Treatment.AppointmentStatus.AWAITING_PATIENT_RESPONSE) {
            throw new WorkflowConflictException("Treatment is not awaiting a patient response");
        }

        String patientProcessId = treatment.getPatientProcessInstanceId();
        if (patientProcessId == null
                || runtimeService.createProcessInstanceQuery().processInstanceId(patientProcessId).singleResult() == null) {
            throw new WorkflowConflictException("The patient workflow is no longer active");
        }

        Object confirmationValue = runtimeService.getVariable(patientProcessId, "confirmation");
        if (!(confirmationValue instanceof Boolean)) {
            throw new WorkflowConflictException("The clinic decision has not reached the patient workflow");
        }

        Map<String, Object> variables = new HashMap<>();
        variables.put("accept", accepted);
        variables.put("done", !accepted);

        if (accepted && !treatment.isClinicConfirmed()) {
            if (treatment.getProposedDate() == null || treatment.getProposedTime() == null) {
                throw new WorkflowConflictException("The proposed appointment details are missing");
            }
            treatment.setDate(treatment.getProposedDate());
            treatment.setTime(treatment.getProposedTime());
            treatment.setProposedDate(null);
            treatment.setProposedTime(null);
        }

        if (accepted) {
            variables.put("requestedDate", formatDate(treatment.getDate()));
            variables.put("requestedTime", requireTime(treatment.getTime()).toString());
            variables.put("duration", calculateAppointmentDuration(treatment.getDate(), treatment.getTime()));
        }

        if (Boolean.TRUE.equals(confirmationValue)) {
            runtimeService.createMessageCorrelation("PatientConfirmationResponse")
                    .processInstanceId(patientProcessId)
                    .setVariables(variables)
                    .correlate();
        } else {
            Task responseTask = requireActiveTask(patientProcessId, PATIENT_ALTERATION_RESPONSE_TASK);
            taskService.complete(responseTask.getId(), variables);
        }

        treatment.setStatus(accepted
                ? Treatment.AppointmentStatus.CONFIRMED
                : Treatment.AppointmentStatus.CANCELED);
        return treatmentRepository.save(treatment);
    }

    public boolean isFeedbackAvailable(Long treatmentId, Long userId) {
        Treatment treatment = getTreatmentForUser(treatmentId, userId);
        if (treatment.getStatus() != Treatment.AppointmentStatus.CONFIRMED
                || treatment.getPatientProcessInstanceId() == null
                || feedbackRepository.existsByTreatmentId(treatmentId)) {
            return false;
        }

        String patientProcessId = treatment.getPatientProcessInstanceId();
        if (runtimeService.createProcessInstanceQuery().processInstanceId(patientProcessId).singleResult() == null) {
            return false;
        }

        if (!Boolean.TRUE.equals(runtimeService.getVariable(patientProcessId, "feedbackRequested"))) {
            return false;
        }

        return findTask(patientProcessId, PATIENT_FEEDBACK_TASK) != null;
    }

    public Feedback submitFeedback(Long treatmentId, Long userId, String rating, String comments) {
        if (rating == null || !List.of("Excellent", "Good", "Satisfactory", "Poor").contains(rating)) {
            throw new IllegalArgumentException("The feedback rating is invalid");
        }

        Treatment treatment = getTreatmentForUser(treatmentId, userId);
        if (!isFeedbackAvailable(treatmentId, userId)) {
            throw new WorkflowConflictException("Feedback is not currently available for this treatment");
        }

        Task feedbackTask = requireActiveTask(treatment.getPatientProcessInstanceId(), PATIENT_FEEDBACK_TASK);
        Feedback feedback = new Feedback();
        feedback.setTreatmentId(treatmentId);
        feedback.setUserId(userId);
        feedback.setRating(rating);
        feedback.setComments(comments == null || comments.isBlank() ? null : comments.trim());
        Feedback savedFeedback = feedbackRepository.save(feedback);

        Map<String, Object> variables = new HashMap<>();
        variables.put("feedbackSubmitted", true);
        variables.put("feedbackRating", rating);
        taskService.complete(feedbackTask.getId(), variables);

        treatment.setStatus(Treatment.AppointmentStatus.COMPLETED);
        treatmentRepository.save(treatment);
        return savedFeedback;
    }

    public List<ClinicTreatmentView> getClinicQueue() {
        List<Treatment> queue = treatmentRepository.findByStatusInOrderByDateAscTimeAsc(List.of(
                Treatment.AppointmentStatus.ACTIVE,
                Treatment.AppointmentStatus.AWAITING_CLINIC_DECISION
        ));
        return queue.stream().map(this::toClinicTreatmentView).toList();
    }

    public ClinicTreatmentView getClinicTreatmentView(Long treatmentId) {
        return toClinicTreatmentView(getTreatment(treatmentId));
    }

    private ClinicTreatmentView toClinicTreatmentView(Treatment treatment) {
        User patient = userRepository.findById(treatment.getUserId()).orElse(null);
        String patientName = patient == null || patient.getUserName() == null
                ? (patient == null ? "Unknown patient" : patient.getEmail())
                : patient.getUserName();

        return new ClinicTreatmentView(
                treatment.getId(),
                treatment.getUserId(),
                patientName,
                patient == null ? null : patient.getEmail(),
                treatment.getType(),
                formatDateOrNull(treatment.getDate()),
                treatment.getTime() == null ? null : treatment.getTime().toString(),
                treatment.getNotes(),
                treatment.getStatus() == null ? null : treatment.getStatus().name(),
                treatment.isClinicConfirmed(),
                clinicDecisionMode(treatment),
                formatDateOrNull(treatment.getProposedDate()),
                treatment.getProposedTime() == null ? null : treatment.getProposedTime().toString(),
                treatment.getClinicComments()
        );
    }

    private String clinicDecisionMode(Treatment treatment) {
        if (treatment.getStatus() == Treatment.AppointmentStatus.ACTIVE) {
            return "REVIEW";
        }
        if (treatment.getStatus() != Treatment.AppointmentStatus.AWAITING_CLINIC_DECISION) {
            return "NONE";
        }
        if (findTask(treatment.getProcessInstanceId(), CLINIC_CONFIRMATION_TASK) != null) {
            return "CONFIRM";
        }
        if (findTask(treatment.getProcessInstanceId(), CLINIC_ALTERATION_TASK) != null) {
            return "ALTER";
        }
        return "UNKNOWN";
    }

    private String formatDateOrNull(Date date) {
        return date == null ? null : formatDate(date);
    }

    public Treatment getTreatment(Long treatmentId) {
        return treatmentRepository.findById(treatmentId)
                .orElseThrow(() -> new ResourceNotFoundException("Treatment " + treatmentId + " not found"));
    }

    public List<Treatment> getTreatmentsForUser(Long userId) {
        if (userId == null || !userRepository.existsById(userId)) {
            throw new ResourceNotFoundException("Patient not found");
        }
        return treatmentRepository.findByUserIdOrderByIdDesc(userId);
    }

    public Treatment getTreatmentForUser(Long treatmentId, Long userId) {
        if (userId == null) {
            throw new ResourceNotFoundException("Treatment not found");
        }
        Treatment treatment = getTreatment(treatmentId);
        if (!Objects.equals(treatment.getUserId(), userId)) {
            throw new ResourceNotFoundException("Treatment not found");
        }
        return treatment;
    }

    public Task getTaskByProcessInstanceId(String processInstanceId) {
        return taskService.createTaskQuery().processInstanceId(processInstanceId).active().singleResult();
    }

    @org.springframework.transaction.annotation.Transactional
    public void cancelAppointment(Long appointmentId) {
        Treatment treatment = getTreatment(appointmentId);
        if (treatment.getStatus() == Treatment.AppointmentStatus.COMPLETED
                || treatment.getStatus() == Treatment.AppointmentStatus.CANCELED) {
            throw new WorkflowConflictException("Terminal treatment cannot be canceled");
        }
        treatment.setStatus(Treatment.AppointmentStatus.CANCELED);
        treatmentRepository.save(treatment);
        deleteProcessIfActive(treatment.getProcessInstanceId(), "Appointment canceled");
        deleteProcessIfActive(treatment.getPatientProcessInstanceId(), "Appointment canceled");
    }

    @org.springframework.transaction.annotation.Transactional
    public void completeAppointment(Long appointmentId) {
        Treatment treatment = getTreatment(appointmentId);
        if (treatment.getStatus() != Treatment.AppointmentStatus.CONFIRMED) {
            throw new WorkflowConflictException("Only a confirmed treatment can be completed");
        }
        treatment.setStatus(Treatment.AppointmentStatus.COMPLETED);
        treatmentRepository.save(treatment);
        deleteProcessIfActive(treatment.getProcessInstanceId(), "Appointment completed");
        deleteProcessIfActive(treatment.getPatientProcessInstanceId(), "Appointment completed");
    }

    private Task requireActiveTask(String processInstanceId, String taskDefinitionKey) {
        Task task = findTask(processInstanceId, taskDefinitionKey);
        if (task == null) {
            throw new WorkflowConflictException("Expected active task " + taskDefinitionKey + " was not found");
        }
        return task;
    }

    private Task findTask(String processInstanceId, String taskDefinitionKey) {
        if (processInstanceId == null) {
            return null;
        }
        return taskService.createTaskQuery()
                .processInstanceId(processInstanceId)
                .taskDefinitionKey(taskDefinitionKey)
                .active()
                .singleResult();
    }

    private void deleteProcessIfActive(String processInstanceId, String reason) {
        if (processInstanceId != null
                && runtimeService.createProcessInstanceQuery().processInstanceId(processInstanceId).singleResult() != null) {
            runtimeService.deleteProcessInstance(processInstanceId, reason);
        }
    }

    private Time requireTime(Time time) {
        if (time == null) {
            throw new IllegalArgumentException("An appointment time is required");
        }
        return time;
    }

    private String formatDate(Date date) {
        if (date == null) {
            throw new IllegalArgumentException("An appointment date is required");
        }
        ZoneId zone = ZoneId.systemDefault();
        LocalDate localDate = date instanceof java.sql.Date sqlDate
                ? sqlDate.toLocalDate()
                : date.toInstant().atZone(zone).toLocalDate();
        return localDate.toString();
    }

    private String calculateAppointmentDuration(Date date, Time time) {
        if (date == null || time == null) {
            throw new IllegalArgumentException("An appointment date and time are required");
        }
        ZoneId zone = ZoneId.systemDefault();
        LocalDate localDate = date instanceof java.sql.Date sqlDate
                ? sqlDate.toLocalDate()
                : date.toInstant().atZone(zone).toLocalDate();
        ZonedDateTime appointment = LocalDateTime.of(localDate, time.toLocalTime()).atZone(zone);
        Duration duration = Duration.between(ZonedDateTime.now(zone), appointment);
        if (duration.isNegative() || duration.isZero()) {
            throw new IllegalArgumentException("The appointment must be in the future");
        }
        return duration.toString();
    }
}
