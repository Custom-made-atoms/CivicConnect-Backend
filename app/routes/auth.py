from fastapi import APIRouter, HTTPException, status, Depends, Request
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from app.supabase_client import (
    sign_up_user, sign_in_user, get_user_from_token, 
    insert_data, get_data, sign_out_user, update_data
)
from app.schemas import (
    UserLogin, UserRegister, AuthResponse, ProfileResponse, 
    TokenResponse, BaseResponse
)
from typing import Optional
import logging

# Configure logging
logger = logging.getLogger(__name__)

# Create router
router = APIRouter()
security = HTTPBearer(auto_error=False)


async def get_current_user(credentials: HTTPAuthorizationCredentials = Depends(security)) -> dict:
    """Get current user from JWT token."""
    if not credentials:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required",
            headers={"WWW-Authenticate": "Bearer"},
        )
    
    try:
        token = credentials.credentials
        user_response = get_user_from_token(token)
        
        if not user_response or not user_response.user:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid authentication credentials",
                headers={"WWW-Authenticate": "Bearer"},
            )
        
        # Get profile data
        profile_data = get_data("profiles", {"id": user_response.user.id})
        if not profile_data:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="User profile not found"
            )
        
        return {
            "user": user_response.user,
            "profile": profile_data[0],
            "token": token
        }
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Authentication error: {str(e)}")
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid authentication credentials",
            headers={"WWW-Authenticate": "Bearer"},
        )


async def get_current_user_optional(credentials: HTTPAuthorizationCredentials = Depends(security)) -> Optional[dict]:
    """Get current user from JWT token, but don't raise error if not authenticated."""
    if not credentials:
        return None
    
    try:
        return await get_current_user(credentials)
    except HTTPException:
        return None


def require_roles(allowed_roles: list):
    """Decorator to require specific roles."""
    def role_checker(current_user: dict = Depends(get_current_user)):
        user_role = current_user["profile"]["role"]
        if user_role not in allowed_roles:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Access denied. Required roles: {', '.join(allowed_roles)}"
            )
        return current_user
    return role_checker


@router.post("/register", response_model=AuthResponse, status_code=status.HTTP_201_CREATED)
async def register(user_data: UserRegister, request: Request):
    """Register a new user."""
    try:
        # Create auth user first
        auth_response = sign_up_user(
            email=user_data.email, 
            password=user_data.password,
            metadata={"full_name": user_data.full_name}
        )
        
        if not auth_response.user:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Failed to create user account"
            )
        
        user_id = auth_response.user.id
        
        # Check if profile already exists (in case of retry or trigger creation)
        existing_profile = get_data("profiles", {"id": user_id})
        
        if existing_profile:
            # Update existing profile with additional data if missing
            profile_data = existing_profile[0]
            
            # Update missing fields
            update_fields = {}
            if not profile_data.get("full_name") and user_data.full_name:
                update_fields["full_name"] = user_data.full_name
            if not profile_data.get("phone") and user_data.phone:
                update_fields["phone"] = user_data.phone
            if not profile_data.get("role"):
                update_fields["role"] = "citizen"
                
            if update_fields:
                updated_profile = update_data("profiles", {"id": user_id}, update_fields)
                profile_data = updated_profile[0] if updated_profile else profile_data
                
        else:
            # Create new profile
            profile_data = {
                "id": user_id,
                "full_name": user_data.full_name,
                "phone": user_data.phone,
                "role": "citizen"
            }
            
            profile_result = insert_data("profiles", profile_data)
            
            if not profile_result:
                raise HTTPException(
                    status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                    detail="Failed to create user profile"
                )
            profile_data = profile_result[0]
        
        # Check if session exists (user might need email confirmation)
        if auth_response.session and auth_response.session.access_token:
            # User can login immediately
            access_token = auth_response.session.access_token
            message = "Registration successful"
        else:
            # User needs email confirmation
            access_token = "pending_confirmation"
            message = "Registration successful. Please check your email to confirm your account."
        
        logger.info(f"User registered successfully: {user_data.email}")
        
        return AuthResponse(
            success=True,
            message=message,
            access_token=access_token,
            user=ProfileResponse(**profile_data)
        )
        
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Registration error for {user_data.email}: {str(e)}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Registration failed: {str(e)}"
        )


@router.post("/login", response_model=AuthResponse)
async def login(user_credentials: UserLogin, request: Request):
    """Login user."""
    try:
        # Authenticate user
        auth_response = sign_in_user(
            email=user_credentials.email, 
            password=user_credentials.password
        )
        
        if not auth_response.user or not auth_response.session:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid email or password"
            )
        
        # Get profile
        profile_data = get_data("profiles", {"id": auth_response.user.id})
        if not profile_data:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="User profile not found"
            )
        
        logger.info(f"User logged in successfully: {user_credentials.email}")
        
        return AuthResponse(
            success=True,
            message="Login successful",
            access_token=auth_response.session.access_token,
            user=ProfileResponse(**profile_data[0])
        )
        
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Login error for {user_credentials.email}: {str(e)}")
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Login failed. Please check your credentials."
        )


@router.post("/logout", response_model=BaseResponse)
async def logout(current_user: dict = Depends(get_current_user)):
    """Logout user."""
    try:
        # Sign out from Supabase (this invalidates the session)
        sign_out_user(current_user["token"])
        
        logger.info(f"User logged out successfully: {current_user['user'].email}")
        
        return BaseResponse(
            success=True,
            message="Logged out successfully"
        )
        
    except Exception as e:
        logger.error(f"Logout error: {str(e)}")
        # Even if logout fails on server side, return success
        # as the client should discard the token anyway
        return BaseResponse(
            success=True,
            message="Logged out successfully"
        )


@router.get("/me", response_model=ProfileResponse)
async def get_current_user_profile(current_user: dict = Depends(get_current_user)):
    """Get current user profile."""
    return ProfileResponse(**current_user["profile"])


@router.post("/verify-token", response_model=TokenResponse)
async def verify_token(current_user: Optional[dict] = Depends(get_current_user_optional)):
    """Verify if the provided token is valid."""
    if current_user:
        return TokenResponse(
            valid=True,
            user=ProfileResponse(**current_user["profile"])
        )
    else:
        return TokenResponse(valid=False)


@router.post("/refresh", response_model=AuthResponse)
async def refresh_access_token(current_user: dict = Depends(get_current_user)):
    """Refresh access token."""
    try:
        # In Supabase, we typically just return the current token
        # as tokens are long-lived. In production, you might want to
        # implement proper token refresh logic
        
        return AuthResponse(
            success=True,
            message="Token is still valid",
            access_token=current_user["token"],
            user=ProfileResponse(**current_user["profile"])
        )
        
    except Exception as e:
        logger.error(f"Token refresh error: {str(e)}")
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Token refresh failed"
        )


@router.get("/roles")
async def get_available_roles():
    """Get list of available user roles."""
    return {
        "roles": [
            {"value": "citizen", "label": "Citizen"},
            {"value": "staff", "label": "Staff"},
            {"value": "supervisor", "label": "Supervisor"},
            {"value": "admin", "label": "Administrator"}
        ]
    }


@router.get("/permissions")
async def get_user_permissions(current_user: dict = Depends(get_current_user)):
    """Get current user's permissions based on role."""
    role = current_user["profile"]["role"]
    
    permissions = {
        "citizen": [
            "create_issue",
            "view_own_issues",
            "update_own_issues",
            "vote_on_issues"
        ],
        "staff": [
            "view_assigned_issues",
            "update_assigned_issues",
            "add_issue_updates",
            "view_assignments"
        ],
        "supervisor": [
            "view_all_issues",
            "assign_issues",
            "view_department_stats",
            "manage_staff_assignments",
            "view_all_assignments"
        ],
        "admin": [
            "view_all_issues",
            "manage_all_issues",
            "manage_users",
            "assign_issues",
            "view_all_stats",
            "manage_system",
            "delete_issues",
            "bulk_operations"
        ]
    }
    
    user_permissions = permissions.get(role, [])
    
    return {
        "role": role,
        "permissions": user_permissions
    }