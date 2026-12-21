package io.camunda.server.clinic.service;

import io.camunda.server.clinic.dto.ClinicInvoice;
import io.camunda.server.clinic.dto.Treatment;
import io.camunda.server.clinic.repository.ClinicInvoiceRepository;
import io.camunda.server.clinic.repository.TreatmentRepository;
import io.camunda.server.clinic.validation.WorkflowConflictException;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;

import java.math.BigDecimal;
import java.util.Optional;

import static org.junit.jupiter.api.Assertions.*;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.Mockito.*;

class ClinicInvoiceServiceTest {
    private ClinicInvoiceRepository invoices;
    private TreatmentRepository treatments;
    private ClinicInvoiceService service;

    @BeforeEach
    void setUp() {
        invoices = mock(ClinicInvoiceRepository.class);
        treatments = mock(TreatmentRepository.class);
        service = new ClinicInvoiceService(invoices, treatments,
                new DemoPricingPolicy("30.00", "0.10", "USD"));
    }

    private Treatment treatment(Treatment.AppointmentStatus status) {
        Treatment result = new Treatment();
        result.setId(42L);
        result.setUserId(7L);
        result.setType("Routine Check Up / Consultancy");
        result.setStatus(status);
        return result;
    }

    @Test
    void createsDraftSnapshotForConfirmedTreatment() {
        when(invoices.findByTreatmentId(42L)).thenReturn(Optional.empty());
        when(treatments.findById(42L)).thenReturn(Optional.of(
                treatment(Treatment.AppointmentStatus.CONFIRMED)));
        when(invoices.save(any(ClinicInvoice.class)))
                .thenAnswer(invocation -> invocation.getArgument(0));

        ClinicInvoice result = service.createDraftAtCheckout(42L);
        assertEquals(7L, result.getPatientId());
        assertEquals(ClinicInvoice.Status.DRAFT, result.getStatus());
        assertEquals("Routine Check Up / Consultancy", result.getTreatmentType());
        assertEquals(new BigDecimal("30.00"), result.getSubtotal());
        assertEquals(new BigDecimal("3.00"), result.getDiscountAmount());
        assertEquals(new BigDecimal("27.00"), result.getTotal());
        verify(invoices, times(1)).save(any(ClinicInvoice.class));
    }

    @Test
    void workflowRetriesReturnExistingSnapshotWithoutRecalculating() {
        ClinicInvoice existing = new ClinicInvoice();
        existing.setTreatmentId(42L);
        existing.setTotal(new BigDecimal("27.00"));
        when(invoices.findByTreatmentId(42L)).thenReturn(Optional.of(existing));

        assertSame(existing, service.createDraftAtCheckout(42L));
        verifyNoInteractions(treatments);
        verify(invoices, never()).save(any(ClinicInvoice.class));
    }

    @Test
    void cancelledTreatmentCannotBeBilled() {
        when(invoices.findByTreatmentId(42L)).thenReturn(Optional.empty());
        when(treatments.findById(42L)).thenReturn(Optional.of(
                treatment(Treatment.AppointmentStatus.CANCELED)));
        assertThrows(WorkflowConflictException.class, () -> service.createDraftAtCheckout(42L));
        verify(invoices, never()).save(any(ClinicInvoice.class));
    }

    @Test
    void readRequiresMatchingPatientOwnership() {
        ClinicInvoice existing = new ClinicInvoice();
        when(invoices.findByTreatmentIdAndPatientId(42L, 7L))
                .thenReturn(Optional.of(existing));
        assertSame(existing, service.findForPatient(42L, 7L).orElseThrow());
        assertTrue(service.findForPatient(42L, 8L).isEmpty());
        verify(invoices).findByTreatmentIdAndPatientId(42L, 8L);
    }
}
