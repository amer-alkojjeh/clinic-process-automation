package io.camunda.server.clinic.service;

import io.camunda.server.clinic.dto.User;
import io.camunda.server.clinic.repository.UserRepository;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.springframework.security.crypto.bcrypt.BCryptPasswordEncoder;

import static org.junit.jupiter.api.Assertions.*;
import static org.mockito.Mockito.*;

class PasswordServiceTest {

    private UserRepository userRepository;
    private PasswordService passwordService;
    private BCryptPasswordEncoder encoder;

    @BeforeEach
    void setUp() {
        userRepository = mock(UserRepository.class);
        encoder = new BCryptPasswordEncoder();
        passwordService = new PasswordService(encoder, userRepository);
    }

    @Test
    void newPasswordsAreStoredAsBcryptHashes() {
        String encoded = passwordService.encode("correct-horse-battery");
        assertNotEquals("correct-horse-battery", encoded);
        assertTrue(encoder.matches("correct-horse-battery", encoded));
    }

    @Test
    void successfulLegacyPlaintextLoginUpgradesStoredPassword() {
        User user = new User("legacy@example.invalid", "Legacy", "legacy-password", "0000000000");
        when(userRepository.save(user)).thenReturn(user);

        assertTrue(passwordService.matchesAndUpgrade(user, "legacy-password"));
        assertNotEquals("legacy-password", user.getPassword());
        assertTrue(encoder.matches("legacy-password", user.getPassword()));
        verify(userRepository).save(user);
    }

    @Test
    void invalidLegacyPasswordDoesNotChangeStoredPassword() {
        User user = new User("legacy@example.invalid", "Legacy", "legacy-password", "0000000000");

        assertFalse(passwordService.matchesAndUpgrade(user, "incorrect"));
        assertEquals("legacy-password", user.getPassword());
        verifyNoInteractions(userRepository);
    }

    @Test
    void bcryptPasswordIsVerifiedWithoutReencoding() {
        String encoded = encoder.encode("correct-password");
        User user = new User("user@example.invalid", "User", encoded, "0000000000");

        assertTrue(passwordService.matchesAndUpgrade(user, "correct-password"));
        assertEquals(encoded, user.getPassword());
        verifyNoInteractions(userRepository);
    }
}
