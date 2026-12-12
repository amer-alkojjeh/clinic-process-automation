package io.camunda.server.clinic.service;

import org.junit.jupiter.api.Test;
import java.math.BigDecimal;

import static org.junit.jupiter.api.Assertions.*;

class DemoPricingPolicyTest {
    @Test
    void preservesOriginalThirtyDollarTenPercentDemonstration() {
        var quote = new DemoPricingPolicy("30.00", "0.10", "USD").quote();
        assertEquals("USD", quote.currency());
        assertEquals(new BigDecimal("30.00"), quote.subtotal());
        assertEquals(new BigDecimal("0.1000"), quote.discountRate());
        assertEquals(new BigDecimal("3.00"), quote.discountAmount());
        assertEquals(new BigDecimal("27.00"), quote.total());
    }

    @Test
    void roundsMoneyOnceAtCentPrecision() {
        var quote = new DemoPricingPolicy("19.99", "0.1250", "usd").quote();
        assertEquals(new BigDecimal("2.50"), quote.discountAmount());
        assertEquals(new BigDecimal("17.49"), quote.total());
    }

    @Test
    void rejectsNegativeAmountsAndInvalidDiscountRates() {
        assertThrows(IllegalArgumentException.class,
                () -> new DemoPricingPolicy("-0.01", "0.10", "USD"));
        assertThrows(IllegalArgumentException.class,
                () -> new DemoPricingPolicy("30.00", "1.01", "USD"));
        assertThrows(IllegalArgumentException.class,
                () -> new DemoPricingPolicy("30.00", "0.10", "not-a-currency"));
        assertThrows(ArithmeticException.class,
                () -> new DemoPricingPolicy("30.001", "0.10", "USD"));
    }
}
