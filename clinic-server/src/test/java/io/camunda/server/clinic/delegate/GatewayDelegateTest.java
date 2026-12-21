package io.camunda.server.clinic.delegate;

import org.camunda.bpm.engine.delegate.DelegateExecution;
import org.junit.jupiter.api.Test;

import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.when;

class GatewayDelegateTest {

    @Test
    void routineCheckupUsesTheRoutineTreatmentBranch() {
        DelegateExecution execution = mock(DelegateExecution.class);
        when(execution.getVariable("treatmentType")).thenReturn("Routine Check Up / Consultancy");
        when(execution.hasVariable(org.mockito.ArgumentMatchers.anyString())).thenReturn(false);

        new GatewayDelegate().execute(execution);

        verify(execution).setVariable("routine", true);
        verify(execution).setVariable("special", false);
    }

    @Test
    void otherTreatmentTypesUseTheSpecialTreatmentBranch() {
        DelegateExecution execution = mock(DelegateExecution.class);
        when(execution.getVariable("treatmentType")).thenReturn("Teeth Whitening");
        when(execution.hasVariable(org.mockito.ArgumentMatchers.anyString())).thenReturn(false);

        new GatewayDelegate().execute(execution);

        verify(execution).setVariable("routine", false);
        verify(execution).setVariable("special", true);
    }
}
