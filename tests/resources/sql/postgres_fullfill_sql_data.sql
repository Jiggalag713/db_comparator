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
