package io.camunda.server.clinic;

import org.junit.jupiter.api.Test;
import org.w3c.dom.Element;
import org.w3c.dom.NodeList;

import javax.xml.parsers.DocumentBuilderFactory;

import static org.junit.jupiter.api.Assertions.*;

class BpmnCheckoutWiringTest {
    @Test
    void checkoutUsesSpringServiceDelegateInsteadOfHardcodedClass() throws Exception {
        var factory = DocumentBuilderFactory.newInstance();
        factory.setNamespaceAware(true);
        try (var stream = getClass().getResourceAsStream("/processes/dentist_bpmn.bpmn")) {
            assertNotNull(stream);
            NodeList tasks = factory.newDocumentBuilder().parse(stream)
                    .getElementsByTagNameNS("http://www.omg.org/spec/BPMN/20100524/MODEL", "serviceTask");
            for (int i = 0; i < tasks.getLength(); i++) {
                Element task = (Element) tasks.item(i);
                if ("Task_02ljvtn".equals(task.getAttribute("id"))) {
                    assertEquals("${checkoutDelegate}", task.getAttributeNS(
                            "http://camunda.org/schema/1.0/bpmn", "delegateExpression"));
                    return;
                }
            }
            fail("Checkout service task was not deployed");
        }
    }
}
