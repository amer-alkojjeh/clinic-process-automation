package io.camunda.server.clinic.delegate;

import org.camunda.bpm.engine.delegate.DelegateExecution;
import org.camunda.bpm.engine.delegate.JavaDelegate;

public class GatewayDelegate implements JavaDelegate {

    @Override
    public void execute(DelegateExecution execution) {
        setDefault(execution, "registered", true);
        setDefault(execution, "ok", true);
        setDefault(execution, "decline", false);
        setDefault(execution, "cancelled", false);

        String treatmentType = (String) execution.getVariable("treatmentType");
        boolean routineTreatment = "Routine Check Up / Consultancy".equalsIgnoreCase(treatmentType);
        setDefault(execution, "routine", routineTreatment);
        setDefault(execution, "special", !routineTreatment);

        setDefault(execution, "error", false);
        setDefault(execution, "done", false);
    }

    private void setDefault(DelegateExecution execution, String name, Object value) {
        if (!execution.hasVariable(name)) {
            execution.setVariable(name, value);
        }
    }
}
