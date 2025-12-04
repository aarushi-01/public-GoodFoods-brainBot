#!/usr/bin/env python3
"""View seeded database data for testing."""

from app.db.session import SessionLocal
from app.db.models import Restaurant, Branch, Reservation, User
from sqlalchemy import func
from datetime import datetime, timedelta

db = SessionLocal()

try:
    print("=" * 60)
    print("📊 GOODFOODS DATABASE DATA")
    print("=" * 60)
    print()
    
    # Summary
    restaurant_count = db.query(Restaurant).count()
    branch_count = db.query(Branch).count()
    cities = db.query(Branch.city, func.count(Branch.id)).group_by(Branch.city).all()
    
    print(f"✅ Restaurants: {restaurant_count}")
    print(f"✅ Branches: {branch_count}")
    print(f"✅ Cities: {len(cities)}")
    print()
    
    # Cities
    print("🏙️  CITIES:")
    print("-" * 60)
    for city, count in sorted(cities):
        print(f"  {city}: {count} branches")
    print()
    
    # Restaurants with branches
    print("🍽️  RESTAURANTS & BRANCHES:")
    print("-" * 60)
    restaurants = db.query(Restaurant).order_by(Restaurant.id).all()
    
    for restaurant in restaurants:
        print(f"\n📍 Restaurant {restaurant.id}: {restaurant.name}")
        print(f"   Description: {restaurant.description}")
        print(f"   Cuisines: {', '.join(restaurant.cuisines[:10])}")
        
        branches = db.query(Branch).filter(Branch.restaurant_id == restaurant.id).order_by(Branch.city, Branch.id).all()
        current_city = None
        for branch in branches:
            if branch.city != current_city:
                current_city = branch.city
                print(f"\n   🏙️  {current_city}:")
            
            rating = branch.features.get('rating', 'N/A') if branch.features else 'N/A'
            has_bar = '🍺' if branch.features.get('has_bar') else ''
            outdoor = '🌳' if branch.features.get('outdoor') else ''
            family = '👨‍👩‍👧' if branch.features.get('family_friendly') else ''
            
            print(f"      Branch {branch.id:2d}: {branch.name:30s}")
            print(f"         Capacity: {branch.max_capacity:3d} | Rating: {rating} | {has_bar}{outdoor}{family}")
            print(f"         Address: {branch.address}")
            # Tables info not available in model
    
    print()
    print("=" * 60)
    print("📝 TEST QUERY EXAMPLES")
    print("=" * 60)
    print()
    
    # Example queries
    print("1. Search in Bangalore:")
    bangalore_branches = db.query(Branch).filter(Branch.city == "Bangalore").limit(3).all()
    for b in bangalore_branches:
        print(f"   - Branch {b.id}: {b.restaurant.name} - {b.name}")
    print()
    
    print("2. Search North Indian cuisine:")
    north_indian = db.query(Restaurant).filter(Restaurant.cuisines.contains(["North Indian"])).first()
    if north_indian:
        branches = db.query(Branch).filter(Branch.restaurant_id == north_indian.id).limit(2).all()
        for b in branches:
            print(f"   - Branch {b.id}: {b.restaurant.name} - {b.name} ({b.city})")
    print()
    
    print("3. Sample branch IDs for testing:")
    sample_branches = db.query(Branch).limit(5).all()
    for b in sample_branches:
        print(f"   - Branch {b.id}: {b.restaurant.name} - {b.name} ({b.city})")
    print()
    
    # Reservations
    reservation_count = db.query(Reservation).count()
    print(f"📅 Reservations: {reservation_count}")
    if reservation_count > 0:
        recent = db.query(Reservation).order_by(Reservation.reservation_time.desc()).limit(3).all()
        print("   Recent reservations:")
        for r in recent:
            print(f"   - Reservation {r.id}: Branch {r.branch_id}, {r.party_size} people, {r.reservation_time}")
    print()
    
    # Users
    user_count = db.query(User).count()
    print(f"👤 Users: {user_count}")
    if user_count > 0:
        users = db.query(User).limit(3).all()
        for u in users:
            print(f"   - {u.phone_number}: {u.name or 'No name'}")
            if u.preferred_cuisines:
                print(f"     Preferences: {', '.join(u.preferred_cuisines)}")
    print()
    
    print("=" * 60)
    print("💡 TESTING TIPS")
    print("=" * 60)
    print()
    print("Use these in your WhatsApp/bot queries:")
    print()
    print("✅ Cities: " + ", ".join([c[0] for c in cities]))
    print()
    print("✅ Sample branch IDs: " + ", ".join([str(b.id) for b in sample_branches[:5]]))
    print()
    print("✅ Cuisines available: North Indian, South Indian, Chinese, Italian, Mexican, Continental")
    print()
    print("✅ Example queries:")
    print('   - "Find me a restaurant for 4 people in Bangalore"')
    print('   - "Book a table at branch 1 for 2 people tomorrow at 7pm"')
    print('   - "Check availability at branch 2 for 4 people tonight"')
    print('   - "Find North Indian restaurants in Mumbai"')
    print()
    
finally:
    db.close()

