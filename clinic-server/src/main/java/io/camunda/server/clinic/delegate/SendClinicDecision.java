package io.camunda.server.clinic.delegate;

import org.camunda.bpm.engine.RuntimeService;
import org.camunda.bpm.engine.delegate.DelegateExecution;
import org.camunda.bpm.engine.delegate.JavaDelegate;
import org.springframework.stereotype.Component;

import java.util.HashMap;
import java.util.Map;

@Component("sendClinicDecision")
public class SendClinicDecision implements JavaDelegate {

    private final RuntimeService runtimeService;

    public SendClinicDecision(RuntimeService runtimeService) {
        this.runtimeService = runtimeService;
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
    }
}
