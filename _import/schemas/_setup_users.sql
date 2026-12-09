-- =====================================================================
-- Schema owner setup.  Run as ADMIN before loading the six schemas.
-- Creates one Oracle user per benchmark schema (idempotent: drops first).
-- =====================================================================
SET SERVEROUTPUT ON
DECLARE
    TYPE t_arr IS TABLE OF VARCHAR2(30);
    users t_arr := t_arr(
        'SALES_ORDER', 'UNIVERSITY', 'ASSET_MGMT',
        'HEALTHCARE', 'CORE_BANKING', 'INSURANCE'
    );
    pwd VARCHAR2(60) := '&schema_pwd';   -- pass with: DEFINE schema_pwd = <value from SCHEMA_PWD env>
BEGIN
    FOR i IN 1 .. users.COUNT LOOP
        BEGIN
            EXECUTE IMMEDIATE 'DROP USER ' || users(i) || ' CASCADE';
            DBMS_OUTPUT.PUT_LINE('Dropped existing user ' || users(i));
        EXCEPTION
            WHEN OTHERS THEN
                IF SQLCODE != -1918 THEN   -- ORA-01918: user does not exist
                    RAISE;
                END IF;
        END;
        EXECUTE IMMEDIATE 'CREATE USER ' || users(i) ||
                          ' IDENTIFIED BY "' || pwd || '"';
        EXECUTE IMMEDIATE 'GRANT CONNECT, RESOURCE TO ' || users(i);
        EXECUTE IMMEDIATE 'ALTER USER ' || users(i) || ' QUOTA UNLIMITED ON DATA';
        DBMS_OUTPUT.PUT_LINE('Created user ' || users(i));
    END LOOP;
END;
/
