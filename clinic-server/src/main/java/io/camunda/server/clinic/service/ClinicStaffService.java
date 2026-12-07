package io.camunda.server.clinic.service;

import io.camunda.server.clinic.dto.*;
import io.camunda.server.clinic.repository.ClinicStaffRepository;
import io.camunda.server.clinic.validation.ResourceNotFoundException;
import io.camunda.server.clinic.validation.WorkflowConflictException;
import jakarta.transaction.Transactional;
import org.springframework.security.crypto.password.PasswordEncoder;
import org.springframework.stereotype.Service;

import java.nio.charset.StandardCharsets;
import java.util.List;
import java.util.Locale;
import java.util.Optional;

@Service
public class ClinicStaffService {

    private final ClinicStaffRepository repository;
    private final PasswordEncoder passwordEncoder;

    public ClinicStaffService(ClinicStaffRepository repository, PasswordEncoder passwordEncoder) {
        this.repository = repository;
        this.passwordEncoder = passwordEncoder;
    }

    @Transactional
    public Optional<ClinicStaffAccountView> authenticate(String username, String rawPassword) {
        if (username == null || username.isBlank() || rawPassword == null || rawPassword.isBlank()) {
            return Optional.empty();
        }

        return repository.findByUsernameIgnoreCase(normalizeUsername(username))
                .filter(ClinicStaffAccount::isEnabled)
                .filter(account -> passwordEncoder.matches(rawPassword, account.getPasswordHash()))
                .map(ClinicStaffAccountView::from);
    }

    @Transactional
    public List<ClinicStaffAccountView> listAccounts() {
        return repository.findAllByOrderByDisplayNameAsc().stream()
                .map(ClinicStaffAccountView::from)
                .toList();
    }

    @Transactional
    public ClinicStaffAccountView createStaffAccount(ClinicStaffCreateRequest request) {
        String username = normalizeUsername(request.username());
        if (repository.findByUsernameIgnoreCase(username).isPresent()) {
            throw new WorkflowConflictException("A clinic account with this username already exists.");
        }
        if (request.password().getBytes(StandardCharsets.UTF_8).length > 72) {
            throw new IllegalArgumentException("Password must not exceed 72 UTF-8 bytes.");
        }

        ClinicStaffAccount account = new ClinicStaffAccount();
        account.setUsername(username);
        account.setDisplayName(request.displayName().trim());
        account.setPasswordHash(passwordEncoder.encode(request.password()));
        account.setRole(ClinicStaffRole.CLINIC_STAFF);
        account.setEnabled(true);
        return ClinicStaffAccountView.from(repository.save(account));
    }

    @Transactional
    public ClinicStaffAccountView setStaffEnabled(Long id, boolean enabled) {
        ClinicStaffAccount account = repository.findById(id)
                .orElseThrow(() -> new ResourceNotFoundException("Clinic staff account not found."));
        if (account.getRole() != ClinicStaffRole.CLINIC_STAFF) {
            throw new IllegalArgumentException("The bootstrap administrator cannot be managed as a staff account.");
        }
        account.setEnabled(enabled);
        return ClinicStaffAccountView.from(repository.save(account));
    }

    @Transactional
    public ClinicStaffAccount ensureBootstrapAdministrator(
            String username, String displayName, String rawPassword) {
        if (username == null || username.isBlank() || rawPassword == null || rawPassword.isBlank()) {
            throw new IllegalStateException("CLINIC_STAFF_USERNAME and CLINIC_STAFF_PASSWORD must be configured.");
        }
        if (rawPassword.getBytes(StandardCharsets.UTF_8).length > 72) {
            throw new IllegalStateException("The bootstrap administrator password must not exceed 72 UTF-8 bytes.");
        }

        String normalizedUsername = normalizeUsername(username);
        Optional<ClinicStaffAccount> existing = repository.findByUsernameIgnoreCase(normalizedUsername);
        if (existing.isPresent()) {
            if (existing.get().getRole() != ClinicStaffRole.CLINIC_ADMIN) {
                throw new IllegalStateException("The configured bootstrap account exists but is not a clinic administrator.");
            }
            return existing.get();
        }

        ClinicStaffAccount administrator = new ClinicStaffAccount();
        administrator.setUsername(normalizedUsername);
        administrator.setDisplayName(displayName == null || displayName.isBlank()
                ? "Clinic Administrator" : displayName.trim());
        administrator.setPasswordHash(passwordEncoder.encode(rawPassword));
        administrator.setRole(ClinicStaffRole.CLINIC_ADMIN);
        administrator.setEnabled(true);
        return repository.save(administrator);
    }

    private String normalizeUsername(String username) {
        return username.trim().toLowerCase(Locale.ROOT);
    }
}
