package org.ga4gh.refcloud.api.testsupport;

import com.nimbusds.jose.JOSEException;
import com.nimbusds.jose.JWSAlgorithm;
import com.nimbusds.jose.JWSHeader;
import com.nimbusds.jose.crypto.RSASSASigner;
import com.nimbusds.jose.jwk.JWKSet;
import com.nimbusds.jose.jwk.RSAKey;
import com.nimbusds.jose.jwk.gen.RSAKeyGenerator;
import com.nimbusds.jwt.JWTClaimsSet;
import com.nimbusds.jwt.SignedJWT;
import com.sun.net.httpserver.HttpServer;
import java.io.IOException;
import java.io.OutputStream;
import java.io.UncheckedIOException;
import java.net.InetAddress;
import java.net.InetSocketAddress;
import java.nio.charset.StandardCharsets;
import java.time.Duration;
import java.time.Instant;
import java.util.Date;
import java.util.UUID;

// stands in for Hydra: a JWKS on 127.0.0.1 that core-api fetches its signing keys from (jwk-set-uri, as it fetches
// Hydra's), and tokens signed with its key, as Hydra issues passports. one per test JVM
public final class TestJwks {

    // application.yml's issuer-uri: the iss core-api requires (Hydra's public URL)
    public static final String ISSUER = "https://refcloud.ga4gh.localhost";

    private static final String PATH = "/.well-known/jwks.json";

    private static RSAKey signingKey;

    private static RSAKey otherKey;

    private static String jwkSetUri;

    private TestJwks() {}

    // starts the JWKS once; its URL
    public static synchronized String jwkSetUri() {
        if (jwkSetUri != null) {
            return jwkSetUri;
        }
        try {
            signingKey = newKey();
            // a key core-api doesn't know: a forged token
            otherKey = newKey();
            byte[] jwks = new JWKSet(signingKey.toPublicJWK()).toString().getBytes(StandardCharsets.UTF_8);
            HttpServer server = HttpServer.create(new InetSocketAddress(InetAddress.getLoopbackAddress(), 0), 0);
            server.createContext(PATH, exchange -> {
                exchange.getResponseHeaders().add("Content-Type", "application/json");
                exchange.sendResponseHeaders(200, jwks.length);
                try (OutputStream body = exchange.getResponseBody()) {
                    body.write(jwks);
                }
            });
            // a daemon thread, so the server stops with the JVM
            server.setExecutor(command -> {
                Thread thread = new Thread(command, "test-jwks");
                thread.setDaemon(true);
                thread.start();
            });
            server.start();
            jwkSetUri = "http://127.0.0.1:" + server.getAddress().getPort() + PATH;
            return jwkSetUri;
        } catch (IOException exception) {
            throw new UncheckedIOException("could not start the test JWKS", exception);
        }
    }

    // a passport for the user, valid for ten minutes
    public static String token(String subject) {
        jwkSetUri();
        return sign(signingKey, ISSUER, subject, Instant.now().plus(Duration.ofMinutes(10)));
    }

    // a passport that expired five minutes ago (past the decoder's 60 s clock skew)
    public static String expiredToken(String subject) {
        jwkSetUri();
        return sign(signingKey, ISSUER, subject, Instant.now().minus(Duration.ofMinutes(5)));
    }

    // a passport signed by a key core-api doesn't trust
    public static String forgedToken(String subject) {
        jwkSetUri();
        return sign(otherKey, ISSUER, subject, Instant.now().plus(Duration.ofMinutes(10)));
    }

    // a passport from another issuer, signed with the trusted key
    public static String tokenFromIssuer(String issuer, String subject) {
        jwkSetUri();
        return sign(signingKey, issuer, subject, Instant.now().plus(Duration.ofMinutes(10)));
    }

    private static String sign(RSAKey key, String issuer, String subject, Instant expiresAt) {
        JWTClaimsSet claims = new JWTClaimsSet.Builder()
                .issuer(issuer)
                .subject(subject)
                .issueTime(Date.from(expiresAt.minus(Duration.ofMinutes(10))))
                .expirationTime(Date.from(expiresAt))
                .jwtID(UUID.randomUUID().toString())
                .build();
        SignedJWT jwt = new SignedJWT(
                new JWSHeader.Builder(JWSAlgorithm.RS256).keyID(key.getKeyID()).build(), claims);
        try {
            jwt.sign(new RSASSASigner(key));
        } catch (JOSEException exception) {
            throw new IllegalStateException("could not sign a test token", exception);
        }
        return jwt.serialize();
    }

    private static RSAKey newKey() {
        try {
            return new RSAKeyGenerator(2048).keyID(UUID.randomUUID().toString()).generate();
        } catch (JOSEException exception) {
            throw new IllegalStateException("could not generate a test key", exception);
        }
    }
}
