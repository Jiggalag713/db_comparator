/*PostgreSQL test data, equivalent of fullfill_sql_data.sql (mysql dialect).
Executed inside the postgres container: psql -U postgres < this file.
Unlike mysql, postgres cannot qualify a table by database name
(prod.table would mean a schema), so the script switches the connection
between databases with the psql \c meta-command.*/

create database prod;
create database test;

/* ---------------- prod ---------------- */

\c prod

/*
create metadata
---------------------------------------------------------------------------
create tables with differs metadata
---------------------------------------------------------------------------
create tables with same columns, but in test table third column is absent.*/

create table different_columns (
    column1 varchar(10),
    column2 varchar(10),
    column3 varchar(10)
);

/*create tables with same amount of columns, but one column name in one table differs*/

create table different_column_names (
    column1 varchar(10),
    column2 varchar(10),
    column3 varchar(10)
);

/*create tables with different data types in one column*/

create table different_types (
    column1 varchar(10),
    column2 varchar(10),
    column3 varchar(10)
);

/*
create tables with same metadata
*/

create table one_addition_record (
    first_column int,
    second_column varchar(20)
);

create table one_differ_record (
    first_column int,
    second_column varchar(20)
);

/*
create data
 */

/*insert records into one_addition_record*/
insert into one_addition_record
values
    (1, 'first_record'),
    (2, 'second_record'),
    (3, 'third_record');

/*insert records into one_differ_record*/
insert into one_differ_record
values
    (1, 'first_record'),
    (2, 'second_record'),
    (3, 'third_record');

/*table with identical columns and data, but the prod side carries an extra
index and a foreign key (issue #129: schema object comparison).*/

create table divergence_ref (
    pk_id int primary key
);

create table index_divergence (
    id int,
    ref_id int
);

create index idx_div_ref on index_divergence (ref_id);

alter table index_divergence
    add constraint fk_div foreign key (ref_id)
    references divergence_ref (pk_id);

insert into divergence_ref values (1), (2);
insert into index_divergence values (1, 1), (2, 2);

/*non-public schema (issue #135): compared via the shared pg_schema constant*/

create schema analytics;

create table analytics.hidden_items (
    id int,
    name varchar(10)
);

insert into analytics.hidden_items values (1, 'one'), (2, 'two');

/* ---------------- test ---------------- */

\c test

/*create tables with same columns, but in test table third column is absent*/

create table different_columns (
    column1 varchar(10),
    column2 varchar(10)
);

/*create tables with same amount of columns, but one column name in one table differs*/

create table different_column_names (
    column1 varchar(10),
    column_two varchar(10),
    column3 varchar(10)
);

/*create tables with different data types in one column*/

create table different_types (
    column1 int,
    column2 varchar(10),
    column3 varchar(10)
);

create table one_addition_record (
    first_column int,
    second_column varchar(20)
);

create table one_differ_record (
    first_column int,
    second_column varchar(20)
);

/*insert records into one_addition_record*/
insert into one_addition_record
values
    (1, 'first_record'),
    (2, 'second_record');

/*insert records into one_differ_record*/
insert into one_differ_record
values
    (1, 'first_record'),
    (2, 'not_second_record'),
    (3, 'third_record');

create table divergence_ref (
    pk_id int primary key
);

create table index_divergence (
    id int,
    ref_id int
);

insert into index_divergence values (1, 1), (2, 2);

/*non-public schema (issue #135): one differing record against prod*/

create schema analytics;

create table analytics.hidden_items (
    id int,
    name varchar(10)
);

insert into analytics.hidden_items values (1, 'one'), (2, 'three');
