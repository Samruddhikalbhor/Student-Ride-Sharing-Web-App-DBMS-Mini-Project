-- Sample queries for the report / viva. NOT a runnable script:
-- replace every [placeholder] with a real value before running one.

-- ===============================================
-- Ride Sharing App: SQL Queries with Placeholders
-- ===============================================

-- -----------------------------------------------
-- 1. Search rides by source, destination, and date
-- -----------------------------------------------
SELECT r.ride_id, r.source_location, r.destination_location, r.ride_date, r.ride_time,
       r.seats_offered, u.roll_number AS driver_roll, u.college_name AS driver_college,
       v.vehicle_model, v.vehicle_no
FROM rides r
JOIN users u ON r.driver_id = u.id
JOIN vehicle v ON r.vehicle_id = v.vehicle_id
WHERE r.source_location LIKE '%[search_source]%'
AND r.destination_location LIKE '%[search_destination]%'
AND r.ride_date = '[search_date]'
AND r.seats_offered > 0
AND r.status = 'active'
ORDER BY r.ride_time;

-- -----------------------------------------------
-- 2. Create a new ride request
-- -----------------------------------------------
INSERT INTO Ride_Request (
    passenger_id, rider_source, rider_destination,
    preferred_date, preferred_time, status
) VALUES (
    [passenger_id], '[source]', '[destination]',
    '[date]', '[time]', 'pending'
);

-- -----------------------------------------------
-- 3. Get detailed information about a specific ride
-- -----------------------------------------------
SELECT r.ride_id, r.source_location, r.destination_location, r.ride_date, r.ride_time,
       r.seats_offered, u.roll_number AS driver_roll, u.college_name AS driver_college,
       u.email AS driver_email, v.vehicle_model, v.vehicle_no, v.seats_available,
       COUNT(rp.participation_id) AS current_passengers
FROM rides r
JOIN users u ON r.driver_id = u.id
JOIN vehicle v ON r.vehicle_id = v.vehicle_id
LEFT JOIN Ride_Participation rp ON r.ride_id = rp.ride_id AND rp.role = 'passenger'
WHERE r.ride_id = [ride_id]
GROUP BY r.ride_id, r.source_location, r.destination_location, r.ride_date, r.ride_time,
         r.seats_offered, u.roll_number, u.college_name, u.email, v.vehicle_model,
         v.vehicle_no, v.seats_available;

-- -----------------------------------------------
-- 4. Get all rides a user has participated in
-- -----------------------------------------------
SELECT r.ride_id, r.source_location, r.destination_location, r.ride_date, r.ride_time,
       rp.role, rp.status AS participation_status
FROM Ride_Participation rp
JOIN rides r ON rp.ride_id = r.ride_id
WHERE rp.student_id = [user_id]
ORDER BY r.ride_date DESC, r.ride_time DESC;

-- -----------------------------------------------
-- 5. Get all pending ride requests for a driver
-- -----------------------------------------------
SELECT rr.request_id, rr.rider_source, rr.rider_destination, rr.preferred_date, rr.preferred_time,
       u.roll_number AS passenger_roll, u.college_name AS passenger_college
FROM Ride_Request rr
JOIN users u ON rr.passenger_id = u.id
WHERE rr.matched_ride_id = [ride_id]
AND rr.status = 'pending';

-- -----------------------------------------------
-- 6. Cancel a ride request
-- -----------------------------------------------
UPDATE Ride_Request
SET status = 'cancelled'
WHERE request_id = [request_id]
AND passenger_id = [user_id];

-- -----------------------------------------------
-- 7. Mark a ride as completed
-- -----------------------------------------------
UPDATE rides
SET status = 'completed'
WHERE ride_id = [ride_id]
AND driver_id = [driver_id];

-- -----------------------------------------------
-- 8. Update all participations for the ride
-- -----------------------------------------------
UPDATE Ride_Participation
SET status = 'completed'
WHERE ride_id = [ride_id]
AND status = 'confirmed';

-- -----------------------------------------------
-- 9. Check available seats for a ride
-- -----------------------------------------------
SELECT r.ride_id, r.seats_offered,
       COUNT(rp.participation_id) AS current_passengers,
       (r.seats_offered - COUNT(rp.participation_id)) AS available_seats
FROM rides r
LEFT JOIN Ride_Participation rp ON r.ride_id = rp.ride_id AND rp.role = 'passenger'
WHERE r.ride_id = [ride_id]
GROUP BY r.ride_id;

-- -----------------------------------------------
-- 10. Find rides that match a passenger's request
-- -----------------------------------------------
SELECT r.ride_id, r.source_location, r.destination_location, r.ride_date, r.ride_time,
       r.seats_offered, u.roll_number AS driver_roll, u.college_name AS driver_college,
       v.vehicle_model, v.vehicle_no
FROM rides r
JOIN users u ON r.driver_id = u.id
JOIN vehicle v ON r.vehicle_id = v.vehicle_id
WHERE r.source_location LIKE '%[request_source]%'
AND r.destination_location LIKE '%[request_destination]%'
AND r.ride_date = '[request_date]'
AND r.ride_time BETWEEN '[request_time_min]' AND '[request_time_max]'
AND r.seats_offered > 0
AND r.status = 'active'
ORDER BY r.ride_time;

-- -----------------------------------------------
-- 11. Get all active rides for a driver
-- -----------------------------------------------
SELECT r.ride_id, r.source_location, r.destination_location, r.ride_date, r.ride_time,
       r.seats_offered, COUNT(rp.participation_id) AS current_passengers
FROM rides r
LEFT JOIN Ride_Participation rp ON r.ride_id = rp.ride_id AND rp.role = 'passenger'
WHERE r.driver_id = [driver_id]
AND r.status = 'active'
GROUP BY r.ride_id
ORDER BY r.ride_date, r.ride_time;
