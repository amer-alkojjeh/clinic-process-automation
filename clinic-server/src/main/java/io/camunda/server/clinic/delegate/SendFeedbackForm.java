package io.camunda.server.clinic.delegate;

import org.camunda.bpm.engine.RuntimeService;
import org.camunda.bpm.engine.delegate.DelegateExecution;
import org.camunda.bpm.engine.delegate.JavaDelegate;
import org.camunda.bpm.engine.runtime.ProcessInstance;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.stereotype.Component;

@Component("sendFeedbackForm")
public class SendFeedbackForm implements JavaDelegate {

    private static final Logger LOGGER = LoggerFactory.getLogger(SendFeedbackForm.class);

    private final RuntimeService runtimeService;

    public SendFeedbackForm(RuntimeService runtimeService) {
        this.runtimeService = runtimeService;
    }

    @Override
    public void execute(DelegateExecution execution) {
        String patientProcessInstanceId = (String) execution.getVariable("patientProcessInstanceId");
        Object treatmentId = execution.getVariable("treatmentId");

        if (patientProcessInstanceId == null || treatmentId == null) {
            throw new IllegalStateException("Patient process and treatment identifiers are required to request feedback");
        }

        ProcessInstance patientProcess = runtimeService.createProcessInstanceQuery()
                .processInstanceId(patientProcessInstanceId)
                .singleResult();
        if (patientProcess == null) {
            throw new IllegalStateException("The patient process is no longer active");
        }

        runtimeService.setVariable(patientProcessInstanceId, "feedbackRequested", true);
        runtimeService.setVariable(patientProcessInstanceId, "feedbackTreatmentId", treatmentId);
        LOGGER.info("Feedback is available after the patient workflow reaches its feedback task for treatment {}", treatmentId);
    }
}
