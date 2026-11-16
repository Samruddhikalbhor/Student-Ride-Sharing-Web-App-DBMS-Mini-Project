-- Ride Sharing schema (run this whole file once on an empty database)
CREATE DATABASE IF NOT EXISTS ride_sharing;
USE ride_sharing;

CREATE TABLE IF NOT EXISTS users (
    id INT AUTO_INCREMENT PRIMARY KEY,
    roll_number VARCHAR(20) NOT NULL UNIQUE,
    college_name VARCHAR(100) NOT NULL,
    email VARCHAR(100) NOT NULL UNIQUE,
    password_hash VARCHAR(255) NOT NULL,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- vehicle must exist before rides (rides has a foreign key to it)
CREATE TABLE IF NOT EXISTS vehicle (
    vehicle_id INT PRIMARY KEY AUTO_INCREMENT,
    user_id INT,
    vehicle_no VARCHAR(20) NOT NULL UNIQUE,
    vehicle_model VARCHAR(50) NOT NULL,
    seats_available INT NOT NULL,
    FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
);

-- seats_offered = TOTAL capacity of this ride.
-- Free seats = seats_offered - confirmed passengers (computed, never decremented).
CREATE TABLE IF NOT EXISTS rides (
    ride_id INT AUTO_INCREMENT PRIMARY KEY,
    driver_id INT NOT NULL,
    vehicle_id INT NOT NULL,
    source_location VARCHAR(100) NOT NULL,
    destination_location VARCHAR(100) NOT NULL,
    ride_date DATE NOT NULL,
    ride_time TIME NOT NULL,
    seats_offered INT NOT NULL,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    status ENUM('active', 'completed', 'cancelled') DEFAULT 'active',
    FOREIGN KEY (driver_id) REFERENCES users(id) ON DELETE CASCADE,
    FOREIGN KEY (vehicle_id) REFERENCES vehicle(vehicle_id) ON DELETE CASCADE,
    INDEX idx_rides_source_dest (source_location, destination_location),
    INDEX idx_rides_date (ride_date)
);

CREATE TABLE IF NOT EXISTS Ride_Participation (
    participation_id INT AUTO_INCREMENT PRIMARY KEY,
    ride_id INT NOT NULL,
    student_id INT NOT NULL,
    role ENUM('driver', 'passenger') NOT NULL,
    status ENUM('confirmed', 'cancelled', 'completed', 'no-show') NOT NULL DEFAULT 'confirmed',
    FOREIGN KEY (ride_id) REFERENCES rides(ride_id) ON DELETE CASCADE,
    FOREIGN KEY (student_id) REFERENCES users(id) ON DELETE CASCADE,
    UNIQUE KEY uq_ride_student (ride_id, student_id)   -- a student has one row per ride
);

CREATE TABLE IF NOT EXISTS Ride_Request (
    request_id INT AUTO_INCREMENT PRIMARY KEY,
    passenger_id INT NOT NULL,
    rider_source VARCHAR(100) NOT NULL,
    rider_destination VARCHAR(100) NOT NULL,
    preferred_date DATE NOT NULL,
    preferred_time TIME NOT NULL,
    status ENUM('matched', 'pending', 'rejected', 'cancelled') NOT NULL DEFAULT 'pending',
    matched_ride_id INT,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    driver_accepted BOOLEAN DEFAULT FALSE,
    FOREIGN KEY (passenger_id) REFERENCES users(id) ON DELETE CASCADE,
    FOREIGN KEY (matched_ride_id) REFERENCES rides(ride_id) ON DELETE SET NULL,
    INDEX idx_ride_request_status (status),
    INDEX idx_request_ride_status (matched_ride_id, status)
);
