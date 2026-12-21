package io.camunda.server.clinic.delegate;

import io.camunda.server.clinic.dto.PatientNotification;
import io.camunda.server.clinic.service.PatientNotificationService;
import org.camunda.bpm.engine.RuntimeService;
import org.camunda.bpm.engine.delegate.DelegateExecution;
import org.camunda.bpm.engine.delegate.JavaDelegate;
import org.springframework.stereotype.Component;

import java.util.HashMap;
import java.util.Map;

@Component("sendClinicDecision")
public class SendClinicDecision implements JavaDelegate {

    private final RuntimeService runtimeService;
    private final PatientNotificationService notifications;

    public SendClinicDecision(RuntimeService runtimeService, PatientNotificationService notifications) {
        this.runtimeService = runtimeService;
        this.notifications = notifications;
    }

    @Override
    public void execute(DelegateExecution execution) {
        String patientProcessInstanceId = (String) execution.getVariable("patientProcessInstanceId");
        if (patientProcessInstanceId == null) {
            throw new IllegalStateException("patientProcessInstanceId is required to notify the patient workflow");
        }

        Map<String, Object> variables = new HashMap<>();
        variables.put("confirmation", execution.getVariable("confirmation"));
        variables.put("proposedDate", execution.getVariable("proposedDate"));
        variables.put("proposedTime", execution.getVariable("proposedTime"));
        variables.put("clinicComments", execution.getVariable("clinicComments"));

        runtimeService.createMessageCorrelation("ClinicDecision")
                .processInstanceId(patientProcessInstanceId)
                .setVariables(variables)
                .correlate();

        Object rawTreatment = execution.getVariable("treatmentId");
        if (!(rawTreatment instanceof Number number)) {
            throw new IllegalStateException("Clinic decision notification requires treatmentId");
        }
        notifications.recordForTreatment(
                number.longValue(), PatientNotification.Kind.CLINIC_DECISION_AVAILABLE);
    }
}
