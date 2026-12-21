package io.camunda.server.clinic.delegate;

import org.camunda.bpm.engine.RuntimeService;
import org.camunda.bpm.engine.delegate.DelegateExecution;
import org.camunda.bpm.engine.delegate.JavaDelegate;
import org.springframework.stereotype.Component;

@Component("sendPatientDecision")
public class SendPatientDecision implements JavaDelegate {

    private final RuntimeService runtimeService;

    public SendPatientDecision(RuntimeService runtimeService) {
        this.runtimeService = runtimeService;
    }

    @Override
    public void execute(DelegateExecution execution) {
        Object treatmentId = execution.getVariable("treatmentId");
        Object acceptedValue = execution.getVariable("accept");
        if (treatmentId == null || !(acceptedValue instanceof Boolean accepted)) {
            throw new IllegalStateException("treatmentId and accept are required to notify the clinic workflow");
        }

        runtimeService.createMessageCorrelation("PatientDecision")
                .processInstanceBusinessKey(String.valueOf(treatmentId))
                .setVariable("decline", !accepted)
                .correlate();
    }
}
