package io.camunda.server.clinic.service;

import io.camunda.server.clinic.dto.Treatment;
import io.camunda.server.clinic.repository.FeedbackRepository;
import io.camunda.server.clinic.repository.TreatmentRepository;
import io.camunda.server.clinic.repository.UserRepository;
import io.camunda.server.clinic.validation.WorkflowConflictException;
import org.camunda.bpm.engine.RuntimeService;
import org.camunda.bpm.engine.TaskService;
import org.camunda.bpm.engine.runtime.ProcessInstance;
import org.camunda.bpm.engine.runtime.ProcessInstanceQuery;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;

import java.util.Optional;

import static org.junit.jupiter.api.Assertions.*;
import static org.mockito.Mockito.*;

class ProcessServiceLifecycleTest {
    private RuntimeService runtime;
    private TreatmentRepository treatments;
    private ProcessService service;

    @BeforeEach
    void setUp() {
        runtime = mock(RuntimeService.class);
        treatments = mock(TreatmentRepository.class);
        service = new ProcessService(runtime, mock(TaskService.class),
                mock(UserRepository.class), treatments, mock(FeedbackRepository.class));
    }

    private Treatment saved(Treatment.AppointmentStatus status) {
        Treatment treatment = new Treatment();
        treatment.setId(42L);
        treatment.setStatus(status);
        treatment.setProcessInstanceId("clinic-process");
        treatment.setPatientProcessInstanceId("patient-process");
        when(treatments.findById(42L)).thenReturn(Optional.of(treatment));
        return treatment;
    }

    @Test
    void completedAppointmentCannotBeCanceled() {
        Treatment treatment = saved(Treatment.AppointmentStatus.COMPLETED);
        assertThrows(WorkflowConflictException.class, () -> service.cancelAppointment(42L));
        assertEquals(Treatment.AppointmentStatus.COMPLETED, treatment.getStatus());
        verify(treatments, never()).save(any());
        verifyNoInteractions(runtime);
    }

    @Test
    void canceledAppointmentCannotBeCompleted() {
        Treatment treatment = saved(Treatment.AppointmentStatus.CANCELED);
        assertThrows(WorkflowConflictException.class, () -> service.completeAppointment(42L));
        assertEquals(Treatment.AppointmentStatus.CANCELED, treatment.getStatus());
        verify(treatments, never()).save(any());
        verifyNoInteractions(runtime);
    }

    @Test
    void pendingClinicReviewCannotBeMarkedCompleted() {
        Treatment treatment = saved(Treatment.AppointmentStatus.ACTIVE);
        assertThrows(WorkflowConflictException.class, () -> service.completeAppointment(42L));
        assertEquals(Treatment.AppointmentStatus.ACTIVE, treatment.getStatus());
        verify(treatments, never()).save(any());
        verifyNoInteractions(runtime);
    }

    @Test
    void cancelingAlreadyCanceledTreatmentDoesNotModifyStateOrProcesses() {
        Treatment treatment = saved(Treatment.AppointmentStatus.CANCELED);
        assertThrows(WorkflowConflictException.class, () -> service.cancelAppointment(42L));
        assertEquals(Treatment.AppointmentStatus.CANCELED, treatment.getStatus());
        verify(treatments, never()).save(any());
        verifyNoInteractions(runtime);
    }

    @Test
    void confirmedTreatmentCanBeCompletedWithoutDeletingInactiveProcesses() {
        Treatment treatment = saved(Treatment.AppointmentStatus.CONFIRMED);
        ProcessInstanceQuery query = mock(ProcessInstanceQuery.class);
        when(runtime.createProcessInstanceQuery()).thenReturn(query);
        when(query.processInstanceId(anyString())).thenReturn(query);

        service.completeAppointment(42L);

        assertEquals(Treatment.AppointmentStatus.COMPLETED, treatment.getStatus());
        verify(treatments).save(treatment);
        verify(runtime, never()).deleteProcessInstance(anyString(), anyString());
    }

    @Test
    void activeTreatmentCanBeCanceledWithoutDeletingInactiveProcesses() {
        Treatment treatment = saved(Treatment.AppointmentStatus.ACTIVE);
        ProcessInstanceQuery query = mock(ProcessInstanceQuery.class);
        when(runtime.createProcessInstanceQuery()).thenReturn(query);
        when(query.processInstanceId(anyString())).thenReturn(query);

        service.cancelAppointment(42L);

        assertEquals(Treatment.AppointmentStatus.CANCELED, treatment.getStatus());
        verify(treatments).save(treatment);
        verify(runtime, never()).deleteProcessInstance(anyString(), anyString());
    }
    @Test
    void cancelingActiveTreatmentDeletesBothActiveCamundaInstances() {
        Treatment treatment = saved(Treatment.AppointmentStatus.ACTIVE);
        ProcessInstanceQuery query = mock(ProcessInstanceQuery.class);
        when(runtime.createProcessInstanceQuery()).thenReturn(query);
        when(query.processInstanceId(anyString())).thenReturn(query);
        when(query.singleResult()).thenReturn(mock(ProcessInstance.class));

        service.cancelAppointment(42L);

        assertEquals(Treatment.AppointmentStatus.CANCELED, treatment.getStatus());
        verify(treatments).save(treatment);
        verify(runtime).deleteProcessInstance("clinic-process", "Appointment canceled");
        verify(runtime).deleteProcessInstance("patient-process", "Appointment canceled");
    }

    @Test
    void completingConfirmedTreatmentDeletesBothActiveCamundaInstances() {
        Treatment treatment = saved(Treatment.AppointmentStatus.CONFIRMED);
        ProcessInstanceQuery query = mock(ProcessInstanceQuery.class);
        when(runtime.createProcessInstanceQuery()).thenReturn(query);
        when(query.processInstanceId(anyString())).thenReturn(query);
        when(query.singleResult()).thenReturn(mock(ProcessInstance.class));

        service.completeAppointment(42L);

        assertEquals(Treatment.AppointmentStatus.COMPLETED, treatment.getStatus());
        verify(treatments).save(treatment);
        verify(runtime).deleteProcessInstance("clinic-process", "Appointment completed");
        verify(runtime).deleteProcessInstance("patient-process", "Appointment completed");
    }

    @Test
    void deletionFailurePropagatesInsteadOfReportingSuccessfulCompletion() {
        saved(Treatment.AppointmentStatus.CONFIRMED);
        ProcessInstanceQuery query = mock(ProcessInstanceQuery.class);
        when(runtime.createProcessInstanceQuery()).thenReturn(query);
        when(query.processInstanceId(anyString())).thenReturn(query);
        when(query.singleResult()).thenReturn(mock(ProcessInstance.class));
        doThrow(new IllegalStateException("Camunda deletion failed"))
                .when(runtime).deleteProcessInstance("patient-process", "Appointment completed");

        assertThrows(IllegalStateException.class, () -> service.completeAppointment(42L));
        verify(runtime).deleteProcessInstance("clinic-process", "Appointment completed");
        verify(runtime).deleteProcessInstance("patient-process", "Appointment completed");
    }
}

