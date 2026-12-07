package io.camunda.server.clinic.config;

import io.camunda.server.clinic.service.ClinicStaffService;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.boot.ApplicationArguments;
import org.springframework.boot.ApplicationRunner;
import org.springframework.stereotype.Component;

@Component
public class ClinicStaffBootstrapRunner implements ApplicationRunner {

    private final ClinicStaffService clinicStaffService;
    private final String username;
    private final String password;
    private final String displayName;

    public ClinicStaffBootstrapRunner(
            ClinicStaffService clinicStaffService,
            @Value("${clinic.staff.bootstrap.username}") String username,
            @Value("${clinic.staff.bootstrap.password}") String password,
            @Value("${clinic.staff.bootstrap.display-name:Clinic Administrator}") String displayName) {
        this.clinicStaffService = clinicStaffService;
        this.username = username;
        this.password = password;
        this.displayName = displayName;
    }

    @Override
    public void run(ApplicationArguments args) {
        clinicStaffService.ensureBootstrapAdministrator(username, displayName, password);
    }
}
