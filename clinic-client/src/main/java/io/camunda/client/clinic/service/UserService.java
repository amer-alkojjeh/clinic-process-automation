# Local Docker Compose configuration only.
# These credentials are for development and must be changed before any shared deployment.

POSTGRES_USER=clinic
POSTGRES_PASSWORD=change-me-local-only
POSTGRES_DB=clinicdb
JDBC_URL=jdbc:postgresql://postgres:5432/clinicdb
POSTGRES_PORT=5432

CAMUNDA_USER=demo
CAMUNDA_PASSWORD=change-me-local-only

SERVER_PORT=8080
CLIENT_PORT=8081
SERVER_BASE_URL=http://clinic-server:8080

# Address used by the Spring Boot server inside the Compose network.
KAFKA_BOOTSTRAP_SERVERS_LOCAL=kafka:9092

# Local-only clinic staff login for the clinic-client interface.
CLINIC_STAFF_USERNAME=clinic
CLINIC_STAFF_PASSWORD=change-me-local-only
